
"use client";

import { useState } from "react";

import { Button } from "@/components/ui";
import { CatalogSearch } from "./CatalogSearch";
import { SongSearch } from "./SongSearch";

export function SearchSource() {
  const [source, setSource] = useState<
    "catalog" | "spotify"
  >("catalog");

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap gap-3">
        <Button
          type="button"
          variant={
            source === "catalog"
              ? "primary"
              : "secondary"
          }
          size="sm"
          aria-pressed={source === "catalog"}
          onClick={() => setSource("catalog")}
        >
          MusicVault Catalog
        </Button>

        <Button
          type="button"
          variant={
            source === "spotify"
              ? "primary"
              : "secondary"
          }
          size="sm"
          aria-pressed={source === "spotify"}
          onClick={() => setSource("spotify")}
        >
          Spotify
        </Button>
      </div>

      {source === "catalog" ? (
        <CatalogSearch />
      ) : (
        <SongSearch />
      )}
    </div>
  );
}
