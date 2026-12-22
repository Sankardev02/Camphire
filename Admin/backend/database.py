import pymysql
from pymysql.cursors import DictCursor


def get_db_connection():
    connection = pymysql.connect(
        host="localhost",
        user="root",
        password="",  # Change this if your MySQL root account has a password
        database="camphire_interview",
        cursorclass=DictCursor,
        autocommit=False
    )

    return connection