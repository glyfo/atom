# Motion effects

Sets deterministic, bounded effect parameters in the shared motion plan. Effects are composed with scene and camera tracks and can be disabled or varied through validated configuration.

Run `atom skill motion-effects --input-dir PROJECT`. Pass `--scene ID` or `--config FILE` to alter one scene.

Limits: Plan A records only CPU 2D and 2.5D effect settings. Shader-based distortion and GPU effects remain pending until WebGL work is approved.
