import sqlite3
import json
import re

def connect_db(db_name="NCTCOG.db"):
    """Connect to the SQLite database."""
    return sqlite3.connect(db_name, check_same_thread=False)

def infer_column_type(value):
    """Infer SQLite column type based on value."""
    if isinstance(value, int):
        return "INTEGER"
    elif isinstance(value, float):
        return "REAL"
    elif isinstance(value, str):
        if re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(\.\d+)?Z?$", value):
            return "DATETIME"
        return "TEXT"
    return "TEXT"

def create_or_update_table(db_conn, table_name, data):
    """
    Push data to a table in the SQLite database. If the table doesn't exist, it will be created.
    Dynamically handles columns based on the data.
    If a record with the same "id" exists, it updates the existing record instead of inserting a new one.

    Args:
        db_conn: SQLite database connection.
        table_name: Name of the table.
        data: List of dictionaries (or a single dictionary) to be inserted or updated.
    """

    table_name = quote_identifier(table_name)
    if not db_conn:
        db_conn = connect_db()
    if isinstance(data, dict):
        data = [data]  # Ensure data is always a list of dictionaries.

    if not data:
        return  # No data to process.

    # Determine column types dynamically
    columns = {}
    for record in data:
        for key, value in record.items():
            if key != "id":
                columns[key] = infer_column_type(value)

    # Create table if it doesn't exist.
    cursor = db_conn.cursor()
    existing_columns = get_table_columns(cursor, table_name)

    if not existing_columns:
        # Create the table dynamically with the inferred column types.
        column_definitions = ["id INTEGER PRIMARY KEY"]
        column_definitions += [f"{col} {columns[col]}" for col in columns]
        create_table_query = f"CREATE TABLE {table_name} ({', '.join(column_definitions)})"
        cursor.execute(create_table_query)
    else:
        # Check if there are new columns to add to the table.
        new_columns = set(columns.keys()) - set(existing_columns)
        for col in new_columns:
            alter_table_query = f"ALTER TABLE {table_name} ADD COLUMN {col} {columns[col]}"
            cursor.execute(alter_table_query)

    for record in data:
        record_id = record.get("id")
        if record_id:
            cursor.execute(f"SELECT 1 FROM {table_name} WHERE id = ?", (record_id,))
            exists = cursor.fetchone()
            if exists:
                # Update existing record
                update_columns = [f"{col} = ?" for col in columns]
                update_query = f"UPDATE {table_name} SET {', '.join(update_columns)} WHERE id = ?"
                values = []
                for col in columns:
                    val = record.get(col)
                    if isinstance(val, (dict, list)):
                        val = json.dumps(val)
                    values.append(val)
                values.append(record_id)
                cursor.execute(update_query, values)
                continue

        # Insert new record
        placeholders = ', '.join(["?"] * (len(columns) + 1))
        insert_query = f"INSERT INTO {table_name} (id, {', '.join(columns.keys())}) VALUES ({placeholders})"
        values = []
        values.append(record_id)
        for col in columns:
            val = record.get(col)
            if isinstance(val, (dict, list)):
                val = json.dumps(val)
            values.append(val)
        cursor.execute(insert_query, values)

    db_conn.commit()

def quote_identifier(identifier):
    identifier = identifier.replace(" ", "_")  # Replace spaces with underscores
    identifier = identifier.replace('"', '""')  # Escape double quotes
    return f'"{identifier}"'

def get_table_columns(cursor, table_name):
    """
    Get the list of columns for a given table.

    Args:
        cursor: SQLite cursor.
        table_name: Name of the table.

    Returns:
        List of column names in the table, or an empty list if the table doesn't exist.
    """
    try:
        cursor.execute(f"PRAGMA table_info({table_name})")
        return [row[1] for row in cursor.fetchall()]
    except sqlite3.OperationalError:
        return []


def load_all_tables_to_cache(db_conn):
    """Load all tables into a cache object."""
    cursor = db_conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [row[0] for row in cursor.fetchall()]
    
    cache = {}
    for table in tables:
        #table = quote_identifier(table)
        cursor.execute(f"SELECT * FROM {table}")
        columns = [desc[0] for desc in cursor.description]
        rows = cursor.fetchall()
        cache[table] = [dict(zip(columns, row)) for row in rows]

        if table == 'attachments':
            cache['attachment_ids'] = {row['id'] for row in cache[table]}
    
    return cache

def count_table_rows(db_conn, table_name):
    """
    Check for the existence of a table and return the number of rows if it exists.
    
    Args:
        db_conn: SQLite database connection.
        table_name: Name of the table.
        
    Returns:
        int: Number of rows in the table if it exists, else None.
    """
    if not db_conn:
        db_conn = connect_db("cache.db")
    cursor = db_conn.cursor()
    
    # Check if the table exists in the database
    cursor.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name=?", (table_name,))
    exists = cursor.fetchone()[0]
    if exists == 0:
        return None
    
    # Table exists, so count the rows
    cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
    row_count = cursor.fetchone()[0]
    return row_count

def empty_tables(conn, table_name=None):
    """
    Empties data from one or all tables in an SQLite database.

    Parameters:
        conn (sqlite3.Connection): The SQLite connection.
        table_name (str, optional): If provided, only the specified table will be cleared.
                                    If None, all user tables will be cleared.

    Note:
        This function will remove all data from the targeted table(s) but will not drop the tables.
        Use with caution!
    """
    cursor = conn.cursor()
    
    # Disable foreign key constraints temporarily for deletion operations
    cursor.execute("PRAGMA foreign_keys = OFF;")
    conn.commit()
    
    if table_name:
        # Clear only the specified table
        try:
            # Check if the table exists before attempting deletion
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table_name,))
            if cursor.fetchone() is None:
                print(f"Table '{table_name}' does not exist.")
            else:
                cursor.execute(f'DELETE FROM "{table_name}";')
                print(f"Emptied table: {table_name}")
        except sqlite3.Error as e:
            print(f"Error clearing table {table_name}: {e}")
    else:
        # Retrieve all user tables (excluding sqlite system tables)
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
        tables = cursor.fetchall()
        
        # Delete all rows from each retrieved table
        for (tbl_name,) in tables:
            try:
                cursor.execute(f'DELETE FROM "{tbl_name}";')
                print(f"Emptied table: {tbl_name}")
            except sqlite3.Error as e:
                print(f"Error clearing table {tbl_name}: {e}")
    
    conn.commit()
    
    # Re-enable foreign key constraints
    cursor.execute("PRAGMA foreign_keys = ON;")
    conn.commit()