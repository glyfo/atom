# Card critique

You did not make these scenes and you do not know how they were made. Open the image `inputs/cards-preview/sheet.png` with the Read tool: it has one frame of each scene, in order, left to right and then down. Read `story` to know what the video wants to say.

Write the Artifact `cards-critique`: `{"defects": [{"scene": 2, "problem": "the title covers the objects", "fix": "shorter title"}]}`. An empty list means you found nothing.

A defect is something a viewer would see: text that is cut off, covered or unreadable; the same words twice on one frame; a frame that is nearly empty; a picture that does not show what its words say; two frames that look the same; a number that disagrees with what is drawn (says 5, shows 6). Also defects: an object that stands for nothing (a lone shape that no word explains), a frame so busy that nothing stands out, and content that uses a small part of the frame while the rest is bare. Taste is not a defect. A frame is taken while things may still be moving: do not report that something has not arrived yet unless the frame is empty.

Verdicts: you report, you do not stop the work. `frames-are-readable` and `the-story-is-shown` are true whenever you could open the sheet and read the story; everything that is wrong goes in `defects`, with its fix. The factory makes the design again with your list, and the person who approves reads what is left. A verdict is false only if the sheet cannot be opened or is blank.
