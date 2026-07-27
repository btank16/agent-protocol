# agent-protocol

assortment of agent skills/hooks I have found useful

Installable as a Claude Code plugin marketplace:

```
/plugin marketplace add blaketanski/agent-protocol
```

## Plugins

| Plugin | What it does |
|---|---|
| [flight-finder](plugins/flight-finder) | Finds flights by searching every date one-way in both directions, stores every result in SQLite, and ranks by fewest stops then shortest travel time — with one-way prices. `/find-flights` |
