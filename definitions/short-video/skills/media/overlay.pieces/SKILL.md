# Overlay pieces

Choose the text that appears over each scene to support what is said.

Read `resolved-media-profile`: `format.max_overlay_characters` is the most characters one overlay may have, and `brand` says how the brand speaks.

- An overlay is a short phrase that says the key word or number of the scene, never the whole sentence that is spoken.
- Use at most one or two overlays per scene, and none on scenes where the picture says enough.
- Each overlay is `{"text": "…", "position": "top" | "center" | "bottom"}`. Use `center` for the hook and `bottom` for the rest unless two overlays share a scene.
- Use only words that the spoken lines or the brand support. Never state a fact that the lines do not say.
