from __future__ import annotations

from database.db import get_db_session
from database.init_db import _aplicar_ajustes_sqlite_fase2, _preencher_slugs_noticias


def main() -> None:
    _aplicar_ajustes_sqlite_fase2()
    with get_db_session() as session:
        total = _preencher_slugs_noticias(session)
    print(f"Migracao de slugs concluida. Registros atualizados: {total}.")


if __name__ == "__main__":
    main()
