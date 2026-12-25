"""Connections: how core and the markets reach a broker (spec §6.1).

A connection is infrastructure, shared by whichever markets need it; a market owns the
keys it asks for, never the connection. A connector package (`upstox`, `ctrader`, `coinbase`)
implements `Connection` (`connector.py`) and the capabilities it can serve (`sources.py`), and
declares itself in the `tradedisha.connectors` entry-point group. A market asks for a role
(`exchange_feed`, `spot_metals`, `metal_futures`), and the settings bind each role to a connector.

`ConnectionHub` (`hub.py`) opens the bound connections a session needs, counts the keys each
market wants on each, and puts every connection's ticks on the one tick bus. Replay and synthetic
stand in for every connection at once (`stand_in.py`).
"""
