Atom GPU diagnostic output

manifest.json is the summary and hardware comparison. responses.json contains full synthetic inputs and outputs in an easy-to-review form.
trace.json is OTLP JSON with one span per request and before/after GPU snapshots.
system-before.json and system-after.json contain node diagnostics. run-N/image-NN.png are the fixed-seed image artifacts.
This test sends no video workload. A valid PNG is a technical check; review the images for visual quality.
