
import psycopg

from app.core.config import AdminSettings, AppSettings


def configure_app_role() -> None:
    admin = AdminSettings()
    application = AppSettings()

    stage = "Administrator connection"

    try:
        # Connect using administrative credentials.
        with psycopg.connect(
            host=admin.db_host,
            port=admin.db_port,
            dbname=admin.postgres_db,
            user=admin.postgres_user,
            password=admin.postgres_password.get_secret_value(),
            connect_timeout=5,
        ) as connection:

            stage = "Application role verification"

            role = connection.execute(
                """
                SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls
                FROM pg_roles
                WHERE rolname = %s
                """,
                (application.app_db_user,),
            ).fetchone()

            if role is None:
                raise SystemExit("Application role does not exist.")

            if any(role):
                raise SystemExit("Application role has excessive privileges.")

            stage = "Application password configuration"

            encoding = connection.info.encoding

            # Generate a SCRAM password verifier locally.
            verifier = connection.pgconn.encrypt_password(
                application.app_db_password.get_secret_value().encode(encoding),
                application.app_db_user.encode(encoding),
                b"scram-sha-256",
            ).decode(encoding)

            # ClientCursor safely binds parameters in administrative DDL.
            with psycopg.ClientCursor(connection) as cursor:
                cursor.execute(
                    "ALTER ROLE ragapp LOGIN PASSWORD %s",
                    (verifier,),
                )

        print("Application role login enabled successfully.")

        stage = "Application database connection"

        # Establish a separate connection using restricted credentials.
        with psycopg.connect(
            host=application.db_host,
            port=application.db_port,
            dbname=application.postgres_db,
            user=application.app_db_user,
            password=application.app_db_password.get_secret_value(),
            connect_timeout=5,
        ) as connection:

            result = connection.execute(
                "SELECT current_database(), session_user, current_user"
            ).fetchone()

            if result != (
                application.postgres_db,
                application.app_db_user,
                application.app_db_user,
            ):
                raise SystemExit("Unexpected database connection identity.")

            print("Application database connection successful.")
            print(f"Database: {result[0]}")
            print(f"Session user: {result[1]}")
            print(f"Current user: {result[2]}")

    except psycopg.Error as error:
        # Report the error category without dumping sensitive SQL.
        raise SystemExit(
            f"{stage} failed: {type(error).__name__}. "
            f"SQLSTATE: {error.sqlstate or 'unavailable'}."
        ) from None


if __name__ == "__main__":
    configure_app_role()
