"""Verify live PostgreSQL connectivity and application role security."""

import asyncio
from contextlib import asynccontextmanager

from sqlalchemy import text

from app.db.session import get_db, engine


async def main():
    dependency = asynccontextmanager(get_db)

    try:
        async with dependency() as session:

            # 1. Verify database connectivity
            result = await session.execute(text("SELECT 1"))
            value = result.scalar_one()

            print("Database connectivity:", value == 1)
            assert value == 1

            # 2. Verify database identity
            result = await session.execute(
                text("SELECT current_database(), current_user")
            )

            database, username = result.one()

            print("Database:", database)
            print("Connected user:", username)

            assert database == "ragdb"
            assert username == "ragapp"

            # 3. Verify restricted role privileges
            result = await session.execute(
                text("""
                    SELECT
                        rolsuper,
                        rolcreatedb,
                        rolcreaterole,
                        rolbypassrls,
                        rolcanlogin
                    FROM pg_roles
                    WHERE rolname = current_user
                """)
            )

            (
                superuser,
                create_db,
                create_role,
                bypass_rls,
                can_login,
            ) = result.one()

            print("Superuser:", superuser)
            print("Can create databases:", create_db)
            print("Can create roles:", create_role)
            print("Can bypass RLS:", bypass_rls)
            print("Can login:", can_login)

            assert not superuser
            assert not create_db
            assert not create_role
            assert not bypass_rls
            assert can_login

            # 4. Verify pgvector extension
            result = await session.execute(
                text("""
                    SELECT extversion
                    FROM pg_extension
                    WHERE extname = 'vector'
                """)
            )

            vector_version = result.scalar_one()

            print("pgvector version:", vector_version)

            # 5. Verify vector distance calculation
            result = await session.execute(
                text("""
                    SELECT '[1,2,3]'::vector
                    <-> '[1,2,3]'::vector
                """)
            )

            distance = result.scalar_one()

            print("Vector distance:", distance)
            assert distance == 0

            print(
                "Active connections during query:",
                engine.pool.checkedout(),
            )

        # 6. Verify connection release
        checked_out = engine.pool.checkedout()

        print("Connections after cleanup:", checked_out)
        assert checked_out == 0

        print("\nALL DATABASE CONNECTIVITY CHECKS PASSED")

    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
