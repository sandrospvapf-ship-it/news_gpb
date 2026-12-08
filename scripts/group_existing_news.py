"""python -m scripts.group_existing_news [--aplicar] [--limite 1000]."""
from __future__ import annotations

import argparse
from collections import Counter

from database.db import engine, get_db_session
from database.models import Noticia, TextoExtraido, VinculoAcontecimento
from services.event_grouping_service import agrupar_texto


def main():
    parser = argparse.ArgumentParser(description="Agrupa o acervo sem alterar textos nem classificacoes manuais.")
    parser.add_argument("--aplicar", action="store_true", help="Persiste os vinculos; sem esta opcao apenas simula.")
    parser.add_argument("--limite", type=int, default=1000)
    args = parser.parse_args()
    if args.limite < 1:
        parser.error("--limite deve ser positivo")
    if args.aplicar:
        # Migracao aditiva isolada: nao reexecuta o enriquecimento do acervo.
        VinculoAcontecimento.__table__.create(bind=engine, checkfirst=True)
    contagem = Counter()
    with get_db_session() as session:
        textos = (session.query(TextoExtraido).join(Noticia, Noticia.texto_extraido_id == TextoExtraido.id)
                  .order_by(TextoExtraido.id).limit(args.limite).all())
        print(f"{'Aplicando' if args.aplicar else 'Simulando'} agrupamento de {len(textos)} noticia(s).", flush=True)
        for indice, texto in enumerate(textos, 1):
            vinculo = agrupar_texto(session, texto, persistir=args.aplicar)
            contagem[vinculo.tipo if vinculo else "sem_vinculo"] += 1
            if vinculo:
                print(f"{texto.id} -> {vinculo.principal_texto_id}: {vinculo.tipo} ({vinculo.similaridade}%) | {texto.titulo}", flush=True)
            if indice % 50 == 0:
                print(f"Processadas: {indice}/{len(textos)}", flush=True)
    print(dict(contagem), flush=True)


if __name__ == "__main__":
    main()
