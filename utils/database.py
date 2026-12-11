import json
import logging

import psycopg2
from psycopg2 import sql

logger = logging.getLogger(__name__)

TEXT_TYPES = ("character varying", "character", "text")
MAX_LISTED_VALUES = 20
MAX_RESULT_ROWS = 1000  # most rows a query hands back to the agent

# Schema text built so far in this process, so each question doesn't rebuild it
_schema_cache = {}

class DatabaseUtil:

    def __init__(self, db_config):
        self.db_config = db_config

        try: 
            self.connection = psycopg2.connect(**db_config)
            self.connection.set_session(readonly=True)

        except Exception as e:
            logger.error("Error connecting to the database: %s", e)
            self.connection = None

    def schema_details(self,schema_name):

        connection = self.connection
        cache_key = (tuple(sorted(self.db_config.items())), schema_name)

        if cache_key in _schema_cache:
            if connection:
                connection.close()
            return _schema_cache[cache_key]

        cursor = connection.cursor()

        schema_info_context = f"Database Schema: {schema_name}\n"

        try: 

            cursor.execute("SELECT table_name from information_schema.tables where table_schema = %s;", (schema_name,))
            tables_list = cursor.fetchall()

            for table in tables_list:
                table_name = table[0]
                schema_info_context = f"{schema_info_context}\nTable: {table_name}\n"

                # Adding Columns & Data Types
                cursor.execute(
                    "SELECT column_name, data_type FROM information_schema.columns "
                    "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position;",
                    (schema_name, table_name),
                )
                columns_list = cursor.fetchall()

                for column in columns_list:
                    column_name = column[0]
                    data_type = column[1]
                    schema_info_context = f"{schema_info_context}  Column: {column_name}, Data Type: {data_type}\n"

                    if data_type in TEXT_TYPES:
                        values = self._few_distinct_values(cursor, schema_name, table_name, column_name)
                        if values:
                            schema_info_context = f"{schema_info_context}    {column_name} values: {', '.join(values)}\n"

                # Adding Sample Data
                cursor.execute(f"SELECT * FROM {schema_name}.{table_name} LIMIT 5;")
                sample_data = cursor.fetchall()
                schema_info_context = f"{schema_info_context}  Sample Data:\n"
                for row in sample_data:
                    schema_info_context = f"{schema_info_context}    {row}\n"

            foreign_keys = self._foreign_keys(cursor, schema_name)
            if foreign_keys:
                schema_info_context = f"{schema_info_context}\nForeign Keys:\n"
                for table_name, column_name, ref_table, ref_column in foreign_keys:
                    schema_info_context = f"{schema_info_context}  {table_name}.{column_name} → {ref_table}.{ref_column}\n"

            _schema_cache[cache_key] = schema_info_context  # only successful builds are cached

        except Exception as e:
            logger.error("Error fetching schema details: %s", e)
            schema_info_context = f"Error fetching schema details: {e}"

        finally:
            if cursor:
                cursor.close()
            if connection:
                connection.close()
        
        return schema_info_context

    def _few_distinct_values(self, cursor, schema_name, table_name, column_name):
        """Sorted distinct values of a column, or [] if there are more than MAX_LISTED_VALUES."""
        query = sql.SQL("SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL LIMIT %s;").format(
            column=sql.Identifier(column_name),
            table=sql.Identifier(schema_name, table_name),
        )
        cursor.execute(query, (MAX_LISTED_VALUES + 1,))
        values = [row[0] for row in cursor.fetchall()]
        return sorted(values) if len(values) <= MAX_LISTED_VALUES else []

    def _foreign_keys(self, cursor, schema_name):
        """(table, column, referenced_table, referenced_column) for each foreign key column."""
        cursor.execute(
            """
            SELECT t.relname, a.attname, rt.relname, ra.attname
            FROM pg_constraint c
            JOIN pg_namespace n ON n.oid = c.connamespace
            JOIN pg_class t ON t.oid = c.conrelid
            JOIN pg_class rt ON rt.oid = c.confrelid
            CROSS JOIN LATERAL unnest(c.conkey, c.confkey) AS k(attnum, ref_attnum)
            JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum
            JOIN pg_attribute ra ON ra.attrelid = c.confrelid AND ra.attnum = k.ref_attnum
            WHERE c.contype = 'f' AND n.nspname = %s
            ORDER BY t.relname, a.attnum;
            """,
            (schema_name,),
        )
        return cursor.fetchall()

    def execute_sql(self, query):
        connection = self.connection
        cursor = None
        try:
            cursor = connection.cursor()
            cursor.execute(query)
            rows = cursor.fetchmany(MAX_RESULT_ROWS)

            # A dict can't hold two keys with the same name (e.g. rider and driver first_name),
            # so number the repeats instead of silently losing a value
            columns = []
            for column in cursor.description:
                name, n = column.name, 2
                while name in columns:
                    name, n = f"{column.name}_{n}", n + 1
                columns.append(name)

            # JSON so the UI can rebuild the table; dates and decimals become text
            return json.dumps([dict(zip(columns, row)) for row in rows], default=str, ensure_ascii=False)
        except Exception as e:
            logger.error("Error executing query: %s", e)
            return f"Error executing query: {e}"
        finally:
            if cursor:
                cursor.close()
            if connection:
                connection.close()


