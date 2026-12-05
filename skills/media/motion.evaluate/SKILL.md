# Motion evaluation

Samples the rendered MP4 at its opening, scene midpoints, and ending. Records frame paths, plan and video hashes, format checks, transition bounds, and questions for visual review.

Run `atom skill motion-evaluate --input-dir PROJECT --video FILE.mp4`. The report and sampled PNG frames are written to `PROJECT/review/motion/` by default.

Limits: Automatic checks cannot judge whether an image is emotionally effective or whether the story feels premium. An operator must inspect the contact sheet and full video.
