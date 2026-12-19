"use client";

import { useEffect, useState } from "react";
import { type Status, api } from "@/lib/api";

/** The running server's settings; null until loaded or if Indexa isn't reachable. */
export function useStatus(): Status | null {
  const [status, setStatus] = useState<Status | null>(null);
  useEffect(() => {
    let live = true;
    api<Status>("/status")
      .then((data) => live && setStatus(data))
      .catch(() => live && setStatus(null));
    return () => {
      live = false;
    };
  }, []);
  return status;
}
