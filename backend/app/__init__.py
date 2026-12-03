import os

# Smart App Control на этой машине блокирует скомпилированные расширения SQLAlchemy.
# SQLAlchemy умеет работать на чистом Python — включаем этот режим до первого импорта.
os.environ.setdefault("DISABLE_SQLALCHEMY_CEXT_RUNTIME", "1")
