import pymysql
import pymysql.cursors
from threading import Lock

class Database:
    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super(Database, cls).__new__(cls)
            cls._instance.connection = None
            cls._instance._lock = Lock()
        return cls._instance

    def connect(self, host, user, password, database, port=3306):
        if self.connection and self.connection.open:
            return
        self.connection = pymysql.connect(
            host=host,
            user=user,
            password=password,
            database=database,
            port=int(port),
            cursorclass=pymysql.cursors.DictCursor,
            autocommit=True
        )
        print("db successfully connected")

    def close(self):
        if self.connection and self.connection.open:
            self.connection.close()
            self.connection = None

    def select(self, query, params=None):
        with self._lock:
            cursor = self.connection.cursor()
            cursor.execute(query, params or ())
            result = cursor.fetchall()
            cursor.close()
            return result

    def execute(self, query, params=None):
        with self._lock:
            cursor = self.connection.cursor()
            cursor.execute(query, params or ())
            rowcount = cursor.rowcount
            cursor.close()
            return rowcount

    def insert(self, query, params=None):
        with self._lock:
            cursor = self.connection.cursor()
            cursor.execute(query, params or ())
            self.connection.commit()
            lastrowid = cursor.lastrowid
            cursor.close()
            return lastrowid

    def delete(self, query, params=None):
        with self._lock:
            cursor = self.connection.cursor()
            cursor.execute(query, params or ())
            rowcount = cursor.rowcount
            cursor.close()
            return rowcount