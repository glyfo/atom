# Motion transitions

Adds frame-bounded transition tracks to the shared motion plan. The default sequence varies opening reveal, matched cuts, masks, and resolution instead of applying one transition to every scene.

Run `atom skill motion-transition --input-dir PROJECT`. Pass `--scene ID` or `--config FILE` to override one boundary. Transition duration is validated against scene duration.

Limits: Plan A uses CPU-rendered 2D and 2.5D operations. WebGL shaders and 3D transitions are not enabled.
