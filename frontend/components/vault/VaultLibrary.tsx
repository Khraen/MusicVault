
"use client";

import { useEffect, useState } from "react";
import Link from "next/link";

import { Surface } from "@/components/ui";
import { getVault, type SavedSong } from "@/lib/vault";

export function VaultLibrary() {
  const [songs, setSongs] = useState<SavedSong[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    async function loadVault() {
      try {
        const result = await getVault();

        if (!result.ok) {
          setError("Couldn't load your vault. Refresh to try again.");
          return;
        }

        setSongs(result.data.items);
      } catch {
        setError("Couldn't connect to MusicVault. Try again.");
      } finally {
        setLoading(false);
      }
    }

    void loadVault();
  }, []);

  if (loading) {
    return (
<output className="text-olive/70">
  Loading your vault...
</output>
    );
  }

  if (error) {
    return (
      <p role="alert" className="text-olive">
        {error}
      </p>
    );
  }

  if (songs.length === 0) {
    return (
      <Surface tone="paper" padding="md">
        <div className="grid gap-4">
          <h2 className="text-[22px] font-semibold text-olive">
            Your vault is empty
          </h2>

          <p className="text-olive/70">
            Keep songs from Swipe or search for songs
            to build your collection.
          </p>

          <Link href="/swipe" className="font-semibold text-green">
            Discover songs
          </Link>
        </div>
      </Surface>
    );
  }

  return (
    <div className="grid gap-6">
      <p className="text-olive/70">
        {songs.length} {songs.length === 1 ? "song" : "songs"} in your vault
      </p>

      <div className="grid gap-4 md:grid-cols-2">
        {songs.map((song) => (
          <Surface
            key={song.song_id}
            as="article"
            tone="paper"
            padding="md"
          >
            <div className="grid gap-2">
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

              <p className="text-[13px] font-semibold text-green">
                {song.preference_type === "liked"
                  ? "Liked"
                  : "Saved"}
              </p>
            </div>
          </Surface>
        ))}
      </div>
    </div>
  );
}
