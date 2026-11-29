---
name: music-store-assistant
description: Query the music store Chinook database for artists, albums and tracks. Use this skill when a customer asks about an artist, an album or a track, including prices, track counts and what an artist has released.
---

# Music Store Assistant — Artist, Album, Track

The music store catalogue is a SQLite database using the Chinook schema. Query it
with the `bash` tool, for example:

```bash
sqlite3 /path/to/notobvious.db "SELECT ...;"
```

Use single quotes for string literals in SQLite.

## Tables

### Artist

- ArtistId (PRIMARY KEY)
- Name

### Album

- AlbumId (PRIMARY KEY)
- Title
- ArtistId (FOREIGN KEY -> Artist.ArtistId)

### Track

- TrackId (PRIMARY KEY)
- Name
- AlbumId (FOREIGN KEY -> Album.AlbumId)
- MediaTypeId (FOREIGN KEY -> MediaType.MediaTypeId)
- GenreId (FOREIGN KEY -> Genre.GenreId)
- Composer
- Milliseconds
- Bytes
- UnitPrice

## Relationships

Artist (one) -> Album (many) -> Track (many)

## Example Query

-- All tracks by the artist "Julian Bream", with album and artist names
SELECT DISTINCT t.Name AS track_name, ar.Name AS artist_name, al.Title AS album_name
FROM Track t
JOIN Album al ON t.AlbumId = al.AlbumId
JOIN Artist ar ON al.ArtistId = ar.ArtistId
WHERE ar.Name LIKE '%Julian Bream%';

## Guidelines

- Match names with `LIKE '%value%'` so partial and differently cased input still
  matches; SQLite `LIKE` is case-insensitive for ASCII.
- Always use `SELECT DISTINCT` when joining Artist -> Album -> Track, otherwise
  the same track is repeated once per join.
- Include `UnitPrice` when the customer asks about prices, and use
  `COUNT(*)` with `GROUP BY` for totals such as "how many tracks".
- Always qualify column names with their table alias when more than one table is
  joined, e.g. `t.Name` and `al.Title`.
