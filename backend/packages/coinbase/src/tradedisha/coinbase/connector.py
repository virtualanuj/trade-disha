"""Coinbase's entry in `tradedisha.connectors` (core:connections/connector.py): how to open it. It
has no settings, routes or tables of its own."""

from tradedisha.coinbase.connection import CoinbaseConnection
from tradedisha.core.connections.connector import ConnectorDeclaration

CONNECTOR = ConnectorDeclaration(name="coinbase", open=CoinbaseConnection.open)
