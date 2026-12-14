
"use client";

import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import {
  Button,
  FormMessage,
  SearchField,
  Surface,
} from "@/components/ui";

import {
  getVault,
  searchCatalog,
  saveCatalogSongToVault,
  type CatalogSong,
} from "@/lib/vault";

export function CatalogSearch() {
  const [query, setQuery] = useState("");
  const [songs, setSongs] = useState<CatalogSong[]>([]);
  const [savedIds, setSavedIds] = useState<Set<string>>(
    new Set(),
  );
  const [savingIds, setSavingIds] = useState<Set<string>>(
    new Set(),
  );

  const [searching, setSearching] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    async function loadVault() {
      try {
        const result = await getVault();

        if (result.ok) {
          setSavedIds(
            new Set(
              result.data.items.map((song) => song.song_id),
            ),
          );
        }
      } catch {
        setError("Couldn't retrieve your saved songs.");
      }
    }

    void loadVault();
  }, []);

  async function handleSearch(
    event: FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault();

    const trimmedQuery = query.trim();

    if (!trimmedQuery) {
      setSongs([]);
      setHasSearched(false);
      setError("");
      return;
    }

    setSearching(true);
    setError("");

    try {
      const result = await searchCatalog(trimmedQuery);

      if (!result.ok) {
        setSongs([]);
        setError("Couldn't search MusicVault. Try again.");
        return;
      }

      setSongs(result.data.items);
    } finally {
      setSearching(false);
      setHasSearched(true);
    }
  }

  async function handleSave(songId: string) {
    setError("");

    setSavingIds((current) => {
      const next = new Set(current);
      next.add(songId);
      return next;
    });

    try {
      const result = await saveCatalogSongToVault(songId);

      if (!result.ok) {
        setError("Couldn't save that song. Try again.");
        return;
      }

      setSavedIds((current) => {
        const next = new Set(current);
        next.add(songId);
        return next;
      });
    } finally {
      setSavingIds((current) => {
        const next = new Set(current);
        next.delete(songId);
        return next;
      });
    }
  }

  return (
    <section
      aria-label="MusicVault catalog search"
      className="grid gap-7"
    >
      <form
        onSubmit={handleSearch}
        className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_auto]"
      >
        <SearchField
          label="Search MusicVault"
          placeholder="Search by song or artist"
          value={query}
          onChange={(event) =>
            setQuery(event.target.value)
          }
        />

        <Button
          type="submit"
          variant="primary"
          size="md"
          loading={searching}
          loadingLabel="Searching"
        >
          Search
        </Button>
      </form>

      {error && (
        <FormMessage tone="error">
          {error}
        </FormMessage>
      )}

      {hasSearched &&
        !searching &&
        songs.length === 0 &&
        !error && (
          <p className="text-olive/70">
            No songs matched your search.
          </p>
        )}

      {songs.length > 0 && (
        <div
          aria-label="Catalog search results"
          className="grid gap-6 md:grid-cols-2"
        >
          {songs.map((song) => (
            <Surface
              key={song.song_id}
              as="article"
              tone="paper"
              padding="md"
            >
              <div className="grid gap-3">
                <h2 className="text-[22px] font-semibold text-olive">
                  {song.title}
                </h2>

                <p className="text-olive/70">
                  {song.artist}
                </p>

                {song.album && (
                  <p className="text-[13px] text-olive/70">
                    {song.album}
                  </p>
                )}

                <Button
                  type="button"
                  variant={
                    savedIds.has(song.song_id)
                      ? "secondary"
                      : "primary"
                  }
                  size="sm"
                  disabled={
                    savedIds.has(song.song_id) ||
                    savingIds.has(song.song_id)
                  }
                  loading={savingIds.has(song.song_id)}
                  loadingLabel="Saving"
                  onClick={() => handleSave(song.song_id)}
                >
                  {savedIds.has(song.song_id)
                    ? "Saved"
                    : "Add to vault"}
                </Button>
              </div>
            </Surface>
          ))}
        </div>
      )}
    </section>
  );
}
