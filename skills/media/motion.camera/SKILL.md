# Motion camera

Creates deterministic 2D camera tracks for slow pushes, pulls, and lateral drift. The default intensity stays small so text and image subjects remain inside the safe area.

Run `atom skill motion-camera --input-dir PROJECT`. Pass `--scene ID` or `--config FILE` to alter an individual scene.

Limits: Camera movement is a 2D transform. It does not simulate optical depth of field or track objects inside a source image.
