from database import get_db_connection

try:
    connection = get_db_connection()
    print("Admin database connection successful!")
    connection.close()

except Exception as error:
    print("Database connection failed:")
    print(error)