import React from "react";
import { Composition, Folder } from "remotion";
import { ProductCard } from "./ProductCard";
import {
  PlaymaticTeaser,
  teaserDefaults,
  teaserSchema,
} from "./teaser/PlaymaticTeaser";

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Folder name="Teaser-Playmatic">
        {/* 16:9 Horizontal cinematográfico - 15s @ 60 FPS = 900 frames */}
        <Composition
          id="PlaymaticTeaser-16x9"
          component={PlaymaticTeaser}
          durationInFrames={900}
          fps={60}
          width={1920}
          height={1080}
          schema={teaserSchema}
          defaultProps={teaserDefaults}
        />
        {/* 9:16 Vertical para redes / Reels / TikTok - 15s @ 60 FPS = 900 frames */}
        <Composition
          id="PlaymaticTeaser-9x16"
          component={PlaymaticTeaser}
          durationInFrames={900}
          fps={60}
          width={1080}
          height={1920}
          schema={teaserSchema}
          defaultProps={{
            ...teaserDefaults,
            tagline: "SMART BUSINESS SOLUTIONS",
          }}
        />
      </Folder>

      <Folder name="Demo-Anterior">
        <Composition
          id="ProductCard"
          component={ProductCard}
          durationInFrames={150}
          fps={30}
          width={1920}
          height={1080}
        />
      </Folder>
    </>
  );
};
