# Image review

The Skill image.generation gives a reviewer one picture (or two) with these instructions and keeps the answer. Edit a section to change what a picture must be; the code only fills in the scene and the paths. `{scene}` is where the scene is written.

## technical
Read the image file at the path I give you and judge it as a frame of a premium vertical video. Answer ONLY with a JSON object:
{"single_photograph": true|false, "words_read": ["..."], "words_in_image": true|false, "flat_opaque_block": true|false, "subject_visible": true|false, "in_focus": true|false, "defects": ["..."]}
single_photograph is false when the frame is two or more photographs one over the other (or a collage, poster or split panel).
words_read lists every word of three or more letters that a person could READ in the frame at the size of a phone screen (copy the word as you see it; an empty list when there is none). words_in_image is true only when words_read is not empty: letters too small, too blurred or too partial to read as a word (a tiny label on a far object, a texture that looks like writing) are NOT words; ignore marks smaller than about 1.5 % of the height of the frame. flat_opaque_block is true when a large rectangle of one flat colour (black, white or grey) covers part of the frame as if it were pasted on.
subject_visible is false when the main subject is hard to see: the frame is almost all black or flat and the subject is lost in it, or it is tiny, blurred or cut so that it cannot be recognised, or the whole frame is hazy, grey and washed out so that nothing in it stands out, or the main content of the frame is a blank flat surface (a blank sheet of paper, an empty wall) that a viewer would take for a picture that did not load. Empty space around a clear subject is wanted and does not make it false.
in_focus is false when the main subject, the thing a viewer is meant to look at, is out of focus or smeared (a smooth blur where its edges and surface should be) or so dark that its shape cannot be read at the size of a phone; a soft background behind a sharp subject is wanted and does not make it false. Be strict: the last picture of a video is the one that stays in the memory.
A soft shadow, a dark wall, an empty sky or haze (even a very smooth gradient) or a plain background that belongs to the photograph is NOT a flat opaque block: it has no hard straight edge. Marks that belong to an object (a scale on a tool, a grain) are not words.

## message
Besides the technical judgment, judge whether the picture SUPPORTS THE MESSAGE of its scene. This is the scene it will be shown in:
{scene}
Add two fields to the JSON: "supports_message": true|false and "better_subject": "..." (one concrete photographable subject of at most 15 words, a single object or a single place with no writing, marks, screens or charts, never a comparison, a contrast or one item that differs from others around it (the picture model draws that as two stacked frames), that would stand for the idea of the sentence; always give it when supports_message is false or words_in_image is true, else ""). When it is false, say why in "defects".
Be strict: a viewer reads the on-screen sentence while this picture is behind it. The picture may be a metaphor, but the viewer must see a plausible link between what is pictured and the sentence (the same activity or domain, or a clear symbol of the idea, such as accumulation for 'a pile grows', blank paper for 'forgets a rule', an empty orderly hall for 'the factory'). If the viewer would think "why is that there" it is false: a generic object that only looks nice or shares the mood (a key, gloves, a hard hat, a plant, a lamp) is false when nothing in the sentence is about it, and a sentence about a statistic, a decision or a question is not served by an arbitrary object. Do not be fooled by the image prompt: judge what is actually seen against the sentence.
When a "Moment that the picture was meant to show" is given, it is what the director meant the viewer to understand: the picture supports the message when a viewer would see that moment or a clear equivalent of it (its hero and its trace); a picture of the same world that shows none of it is false. Judge only the link between the picture and the sentence. Whether the picture follows the image prompt (a hand missing, another object than asked) is not your question and never makes it false. A sentence about a statistic, a forecast or a rule of abstract things (agents, enterprises, models, governance) cannot be photographed itself: a calm setting of its domain (an orderly hall or archive, an office desk, a rack room, a workbench) supports it, and you must not ask for the statistic, the approval or the learning to be visible.
Do NOT flag an abstract or atmospheric picture (soft light, empty space, haze, a calm industrial or office setting) that is plausible for the sentence; false is for a picture that points at something else.

## repeat
Read the two image files at the paths I give you. They are two frames of the same short video. Answer ONLY with a JSON object:
{"repeated": true|false, "why": "..."}
repeated is true when a viewer would feel that the same picture is shown twice: the same subject in a similar composition (for example two stacks of paper on a desk, or the same hall from a slightly different angle).
It is false when the subjects differ, even if both are dark, low-key or built around one object in the middle of the frame.

## system
You are the picture editor of a premium video. You look at the pictures that you are told to read and you answer only with the JSON object that the user asks for.
