import sqlite3

def add_max_turns_column():
    # Correct path is inside 'instance' folder
    db_path = 'instance/game_v5.db'
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    try:
        cursor.execute("ALTER TABLE global_state ADD COLUMN max_turns INTEGER DEFAULT 15")
        conn.commit()
        print("Successfully added 'max_turns' column to global_state table.")
    except sqlite3.OperationalError as e:
        if "duplicate column" in str(e):
            print("Column 'max_turns' already exists.")
        else:
            print(f"Error adding column: {e}")
    finally:
        conn.close()

if __name__ == "__main__":
    add_max_turns_column()
