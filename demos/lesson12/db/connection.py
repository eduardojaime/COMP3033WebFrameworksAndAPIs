"""Database engine and session configuration for SQLAlchemy."""
# Import libraries
import os

# from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# Load environment variables from .env file
# load_dotenv()
from config import DATABASE_URL

# Create a SQLAlchemy engine using the database URL from environment variables
engine = create_engine(
    make_url(DATABASE_URL).update_query_dict({"sslmode": "disable"})
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Define a base class for declarative class definitions
class Base(DeclarativeBase):
    """Base class for SQLAlchemy declarative models."""