"""Commands: driving ports for the use cases that change something.

A command changes the database through the write side (SQLAlchemy), and
returns at most what the caller needs to reply: LogEntry the new entry's ID.
The caller then asks a query for anything it has to display.
"""
