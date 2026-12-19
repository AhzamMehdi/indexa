import { ImageResponse } from "next/og";
import { SITE_NAME, SITE_TAGLINE } from "@/lib/site";
import { TOOLS } from "@/lib/tools";

// Placeholder social card, rendered once at build time. Replace with the real design later.
export const alt = `${SITE_NAME}: ${SITE_TAGLINE}`;
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function Image() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          padding: 80,
          background: "#0a0a0a",
          color: "#fafafa",
        }}
      >
        <div style={{ fontSize: 96, fontWeight: 700 }}>{SITE_NAME}</div>
        <div style={{ fontSize: 48, marginTop: 24, color: "#d4d4d4" }}>{SITE_TAGLINE}</div>
        <div style={{ fontSize: 32, marginTop: 48, color: "#a3a3a3" }}>
          {`${TOOLS.length} free tools · website audit · AI crawler access · structured data`}
        </div>
      </div>
    ),
    size,
  );
}
