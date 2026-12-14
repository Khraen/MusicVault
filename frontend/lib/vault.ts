import type { SpotifyTrack } from "@/types/api";

export type VaultError =
  | "unauthorized"
  | "not_found"
  | "service_unavailable"
  | "unknown";

export type VaultResult<T> =
  | {
      ok: true;
      data: T;
    }
  | {
      ok: false;
      error: VaultError;
    };

export interface SavedSong {
  song_id: string;
  spotify_id: string | null;
  title: string;
  artist: string;
  album: string | null;
  album_image_url: string | null;
  preference_type: "liked" | "saved";
}

export interface VaultResponse {
  items: SavedSong[];
}

export async function getVault(): Promise<
  VaultResult<VaultResponse>
> {
  const response = await fetch("/api/v1/vault", {
    method: "GET",
    credentials: "same-origin",
  });

  if (response.ok) {
    return {
      ok: true,
      data: await response.json(),
    };
  }

  if (response.status === 401) {
    return { ok: false, error: "unauthorized" };
  }

  if (response.status >= 500) {
    return { ok: false, error: "service_unavailable" };
  }

  return { ok: false, error: "unknown" };
}

export async function saveTrackToVault(
  track: SpotifyTrack,
): Promise<VaultResult<SavedSong>> {
  const response = await fetch("/api/v1/vault", {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      track,
    }),
  });

  if (response.ok) {
    return {
      ok: true,
      data: await response.json(),
    };
  }

  if (response.status === 401) {
    return { ok: false, error: "unauthorized" };
  }

  if (response.status === 404) {
    return { ok: false, error: "not_found" };
  }

  if (response.status >= 500) {
    return { ok: false, error: "service_unavailable" };
  }

  return { ok: false, error: "unknown" };
}


export async function removeSongFromVault(
  songId: string,
): Promise<VaultResult<null>> {
  try {
    const response = await fetch(
      `/api/v1/vault/${encodeURIComponent(songId)}`,
      {
        method: "DELETE",
        credentials: "same-origin",
      },
    );

    if (response.ok) {
      return { ok: true, data: null };
    }

    if (response.status === 401) {
      return { ok: false, error: "unauthorized" };
    }

    if (response.status === 404) {
      return { ok: false, error: "not_found" };
    }

    if (response.status >= 500) {
      return { ok: false, error: "service_unavailable" };
    }

    return { ok: false, error: "unknown" };
  } catch {
    return { ok: false, error: "service_unavailable" };
  }
}



export type CatalogSong = Omit<SavedSong, "preference_type">;

export interface CatalogSearchResponse {
  items: CatalogSong[];
}

export async function searchCatalog(
  query: string,
): Promise<VaultResult<CatalogSearchResponse>> {
  try {
    const params = new URLSearchParams({
      q: query,
      limit: "30",
    });

    const response = await fetch(
      `/api/v1/songs/search?${params.toString()}`,
      {
        method: "GET",
        credentials: "same-origin",
      },
    );

    if (response.ok) {
      return {
        ok: true,
        data: await response.json(),
      };
    }

    if (response.status === 401) {
      return { ok: false, error: "unauthorized" };
    }

    if (response.status >= 500) {
      return { ok: false, error: "service_unavailable" };
    }

    return { ok: false, error: "unknown" };
  } catch {
    return { ok: false, error: "service_unavailable" };
  }
}

export async function saveCatalogSongToVault(
  songId: string,
): Promise<VaultResult<SavedSong>> {
  try {
    const response = await fetch("/api/v1/vault", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        song_id: songId,
      }),
    });

    if (response.ok) {
      return {
        ok: true,
        data: await response.json(),
      };
    }

    if (response.status === 401) {
      return { ok: false, error: "unauthorized" };
    }

    if (response.status === 404) {
      return { ok: false, error: "not_found" };
    }

    if (response.status >= 500) {
      return { ok: false, error: "service_unavailable" };
    }

    return { ok: false, error: "unknown" };
  } catch {
    return { ok: false, error: "service_unavailable" };
  }
}
