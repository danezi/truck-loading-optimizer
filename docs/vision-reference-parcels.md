# Vision acceptance: protocol for the 200 reference parcels

This protocol fixes how the vision levels N1 and N2 are accepted (specification §7.1 and §11.1,
VI-01, [ADR-0073](adr/0073-vision-measurement-approach.md)). The owner provides the parcels; the
team runs the measurement and reports the result. The same set is re-measured after every change
of the vision worker, so the results can be compared between versions.

## 1. The set of parcels

200 items, chosen so that every case the dock sees is present:

| Group | Count | Examples |
| --- | --- | --- |
| Small boxes, longest side 10 to 30 cm | 40 | parcels, shoe boxes |
| Medium boxes, 30 to 80 cm | 60 | moving boxes, cartons |
| Large boxes, 80 to 120 cm | 30 | appliance boxes |
| Pallets and loaded pallets | 20 | Euro pallets with goods, stretch-wrapped |
| Non-box shapes | 20 | drums, rolls, bags, furniture parts (VI-06) |
| Difficult surfaces | 20 | white on white, black, glossy tape, transparent film |
| Damaged or deformed | 10 | crushed corners, bulging sides |

Each item gets a number from `R001` to `R200`, written on a removable label that shows no
customer, sender or recipient data.

## 2. True sizes

- Two people measure each item independently with a calibrated tape (class II) or a caliper for
  items under 30 cm, to the millimetre: length, width and height of the bounding box, the item
  standing as it would be loaded.
- When the two readings differ by more than 5 mm, they measure again together. The mean is the
  true size.
- A pseudonym of the person ("A", "B"), the date and the tool are recorded; no names, and no
  comparison between people (IA-01).

## 3. Photos and scans

For N1, per item:

- the printed ArUco marker (check its 10 cm line with the tape before each session) on the floor,
  next to the item, fully visible;
- one photo from above at about 45°, and one from the side for the height;
- three conditions: daylight, warehouse lighting, and one difficult setting (shadow or backlight),
  so 6 photos per item;
- at least two phone models, one of them a mid-range Android device.

For N2, per item: one scan exported as PLY or OBJ from a LiDAR device, and one live WebXR depth
measurement on an Android device with ARCore depth support.

## 4. Data format and storage

- A CSV manifest with one row per item:
  `id, group, length_mm, width_mm, height_mm, measured_by (pseudonym), date, tool`, and one row
  per photo or scan: `id, level, file, device, condition`.
- Files named `R001-n1-top-daylight-1.jpg` and so on.
- The photos and scans stay **outside the public repository**, in the owner's private storage in
  the EU, encrypted at rest, readable only by the owner and the people running the acceptance.
  The repository holds only the manifest format and the evaluation script.
- EXIF data (location, device serial, time) is removed before storing, after applying the
  orientation.
- The acceptance runs on a developer machine or in a protected environment, never in a CI job of
  the public repository holding storage credentials (as for T23).

## 5. Privacy

- No people, faces or number plates in the frame; a photo that shows one is deleted and taken
  again.
- No address labels or customer names visible: cover them before the photo.
- The set is used only for this acceptance and later regression runs. It is kept until the
  Phase 3 acceptance plus 12 months, reviewed at each phase gate, then deleted.

## 6. Evaluation

For each photo or scan, the evaluation script runs the vision worker and compares with the true
size:

- the absolute error per dimension in centimetres;
- whether the result was flagged as low confidence.

## 7. Pass rule

Per level (N1 target ± 2 cm, N2 target ± 1 cm, specification §7.1):

1. at least **95 %** of the measurements are within the target on every dimension;
2. no measurement more than **twice the target** off is given without a low-confidence flag;
3. the report lists the error by group and condition, the pass rate and the low-confidence rate.

A level that fails is not released; the report says which groups fail.
