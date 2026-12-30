---
status: accepted
date: 2026-12-30
---

# 0073 Vision: classical geometry on our own server, ArUco reference (N1), depth from file import or WebXR (N2)

## Context and Problem Statement

The specification measures items from photos at three levels (§7.1): N1 a phone and a printed
reference (± 2 cm), N2 a phone with a depth sensor (± 1 cm), N3 a fixed station (Phase 3). Every
measurement carries a confidence score and is an estimate until a person validates it (VI-01,
IA-03); the acceptance test measures 200 reference parcels within the level's target (§11.1).
The API already keeps vision behind `VisionPort` (ADR-0031): a photo in, a proposed bounding box
with a confidence out, nothing stored.

Plan step P2.13 is an owner decision: on-device or provider measurement, the devices supported
for depth (N2), and the protocol for the 200 reference parcels. The owner delegated it on
2026-12-29 ("choose yourself, always the best option"): this ADR is decided on that standing
instruction and is reversible. Nothing paid is used and no account is opened.

## Decision Drivers

- **Accuracy with a known scale.** One photo has no scale (§7.1). N1 needs a reference of known
  size; N2 needs metric depth. A model that only "looks" at the photo cannot meet ± 2 cm.
- **Privacy (T12, PD-02).** Photos may show people, number plates or customer labels. They should
  not leave our hosting, and are kept in memory only.
- **Determinism and testability (principle 3).** The same photo gives the same measurement, so
  the 200-parcel acceptance can be re-run and compared between versions.
- **Devices at the dock and at home.** Web app first (PWA, ADR-0037): no native app in Phase 2.
- **Cost and lock-in.** Free and open components, EU hosting, behind the existing port.
- **Explainability.** A low confidence says why (marker not found, item cut off, edges unclear).

## Considered Options

1. **Classical geometry on our server**: ArUco marker detection, homography, edge and contour
   detection with OpenCV (Apache 2.0), in a sandboxed vision worker behind `VisionPort`.
2. **Classical geometry in the browser**: the same pipeline in OpenCV.js (WebAssembly).
3. **A cloud vision API** (a general image model of a large provider) estimating sizes.
4. **A learned single-image model** (research such as Parcel3D, §7.1) without a reference.

For N2 (depth):

- **a. Point-cloud file import**: the device's scanning app exports PLY, OBJ or glTF; our server
  fits the minimum oriented bounding box.
- **b. WebXR Depth Sensing** in Chrome on Android devices with the ARCore Depth API, live in the
  web app.
- **c. A native iOS or Android app** reading the LiDAR or depth sensor directly.

### Costs

| Option | Running cost | One-off cost |
| --- | --- | --- |
| 1 Server geometry | CPU only, part of the API hosting (P2.16); no per-photo fee | development |
| 2 Browser geometry | none on our side | development, a WebAssembly bundle of several MB in the PWA |
| 3 Cloud vision API | a fee per image at the provider, an account and a DPA | development |
| 4 Learned model | a GPU for inference, training data | research, labelling |
| a File import | CPU only | development |
| b WebXR depth | none on our side | development |
| c Native app | store accounts (paid developer programmes) and two code bases | high |

### Pros and cons

- **1 Server geometry**
  - Good: deterministic and testable in Python with the rest of the stack; the acceptance run is
    one command on the 200 parcels.
  - Good: photos stay in our hosting, in memory only; one path for live capture and image import
    (VI-02).
  - Good: a reason for every low confidence (marker size in pixels, edge strength, cut-off item).
  - Bad: decoding untrusted images is a parser attack surface: handled like the model server of
    ADR-0072 (T38): its own container, no database access, size and type checked from the bytes.
  - Bad: a photo goes over the network; a poor connection at the dock slows it down.
- **2 Browser geometry**
  - Good: no upload, works offline.
  - Bad: a second implementation to test in the browser; a large bundle against the Lighthouse
    budget (ADR-0047); results differ between devices. Kept for live guidance later.
- **3 Cloud vision API**
  - Bad: no metric scale, so it fails the target; photos leave our hosting (T12); per-image fees
    and an account. Rejected.
- **4 Learned model**
  - Bad: research quality, no metric guarantee, a GPU and training data. Kept as a later aid for
    segmentation of hard backgrounds, never as the measurement itself.
- **a File import**
  - Good: works with any LiDAR device (iPhone and iPad Pro models with LiDAR, Android depth
    phones) through its scanning app; deterministic server code; no native app.
  - Bad: two steps for the user (scan, then upload); the scanning app is not ours.
- **b WebXR depth**
  - Good: live in the web app, one step.
  - Bad: Android Chrome with ARCore depth only; Safari on iOS offers no WebXR depth, so no LiDAR
    from the browser.
- **c Native app**
  - Bad: paid store accounts, two more code bases, a review process. Rejected for Phase 2.

## Decision Outcome

Chosen option: "1 server geometry for N1, a file import plus WebXR depth for N2", all behind
`VisionPort`.

- **N1 (P2.59).** The user photographs the item next to a printed ArUco marker of known size (a
  PDF to print, with a 10 cm check line; an A4 sheet as a fallback reference). The vision worker
  finds the marker, rectifies the floor plane by homography, segments the item by edges and
  contours, and reads length and width; the height comes from a second photo from the side with
  the marker in view, or is entered. Live camera mode captures a still on tap; image import takes
  a file. Every result is an AI estimate until a person validates it (IA-03, DM-02).
- **N2 (P2.60).** Two inputs, the same server code: a point-cloud or mesh file (PLY, OBJ, glTF)
  exported by the device's scanning app, and live depth through WebXR Depth Sensing on Android
  devices with the ARCore Depth API. The worker removes the floor plane and fits the minimum
  oriented bounding box. Supported devices: any device whose scanning app exports one of these
  formats (iPhone and iPad Pro models with LiDAR included); live depth on Android devices listed
  by Google as supporting the ARCore Depth API. iOS live depth needs a native app: not in Phase 2.
- **Confidence.** From measurable quality signals: marker size in pixels and its reprojection
  error, the angle to the floor, edge contrast, whether the item touches the image border, and
  for N2 the point density and the plane fit residual. Below the threshold the user must check
  the values (VI-01); each low confidence gives its reason.
- **Port.** `VisionPort.measure(image)` of ADR-0031 becomes
  `measure(photos: Sequence[Image], reference: ReferenceKind)` for N1 (a top photo and an
  optional side photo) and gains `measure_depth(cloud: PointCloud, unit: LengthUnit)` for N2;
  P2.59 records the change in ADR-0031. Vision stays behind the AI guard and
  `TLO_AI_ENABLED`: its results are estimates (IA-03) and the forms work without it (AS-06).
  Vision calls get a rate limit per account and a quota per tenant, as in ADR-0072
  condition 4.
- **Vision worker (T38).** Its own container, bound to loopback or a private network; off
  loopback it requires its own inbound key and TLS, and holds none of the API's secrets and no
  database access. CPU and memory limits on the container, bounded concurrency, a read-only root
  filesystem and no core dumps. Photos, scans and point clouds are never written to disk, logs,
  the audit trail, error reports or crash dumps. OpenCV (`opencv-python-headless`) and NumPy,
  pinned.
- **Images.** JPEG and PNG only, identified from their magic bytes; the pixel size is read from
  the header before decoding (at most 4,000 × 4,000), at most 10 MB, `OPENCV_IO_MAX_IMAGE_PIXELS`
  set and OpenEXR off. EXIF is ignored except the orientation, which is applied. The browser
  converts other formats (HEIC from iPhones) to JPEG on a canvas before upload, so no HEIC
  decoder enters the worker.
- **Point clouds and meshes (N2).** One pinned parser library, chosen in P2.60 and recorded in
  `docs/assets.md`. Only self-contained files: binary or ASCII PLY, OBJ with `mtllib` and
  `usemtl` ignored, `.glb` or `.gltf` with data URIs only; external references are never
  resolved, compression extensions (Draco, meshopt) are refused. Element, vertex and face counts
  are checked from the header before any allocation (at most 2 million points and 4 million
  faces), NaN and infinite coordinates are refused, and parsing runs in a worker process with a
  memory limit and a hard timeout. PLY and OBJ carry no unit: the user confirms the unit (m, cm,
  mm) unless the file states it, glTF is in metres, and a size outside the level's plausible
  range is refused or gets the low-confidence reason "unit assumed".
- **Capture in the browser.** `Permissions-Policy: camera=(self), xr-spatial-tracking=(self)`; a
  visible capture indicator; a photo is taken only on tap, never from background frames. WebXR
  sends only the derived point cloud, never camera frames, and that cloud is untrusted client
  data with the same limits as a file import.
- **A learned model** may be added later as a segmentation aid behind the same worker, under the
  conditions of ADR-0072 (open weights, pinned, safetensors or ONNX, never pickled checkpoints),
  never as the measurement itself.
- **Reference parcels.** The protocol in
  [the reference-parcel protocol](../vision-reference-parcels.md) fixes the selection of the 200
  parcels, how their true sizes are measured, how they are photographed and scanned, the data
  format, privacy, and the pass rule: at least 95 % of the parcels within the level's target on
  every dimension, and no parcel more than twice the target off without a low confidence.

### Consequences

- Good: no provider, no account, no fee; photos stay in our hosting; deterministic, repeatable
  acceptance; one server path for photos, imports and depth.
- Bad: N1 needs a printed marker or an A4 sheet at hand; N2 live works on Android only, iOS users
  go through a scanning app's export.
- Neutral: the threat model gains the vision worker in T12 and T38; the privacy page lists photos
  and scans as kept in memory only.

### Confirmation

- P2.59 and P2.60: unit tests on synthetic images and point clouds with known sizes (rendered
  markers and boxes), a determinism test (same input, same output), and the acceptance run on the
  200 reference parcels reporting the error per dimension, the pass rate and the low-confidence
  rate per level.
- The vision worker's input checks (formats, headers, counts, units, external references) and
  its container limits are tested like the model server (T38), with hostile files (oversized
  headers, a glTF with an external URI, NaN coordinates, a TIFF renamed `.jpg`).

## More Information

- Specification §7.1 (levels N1 to N3) and §11.1 (acceptance on 200 reference packages).
- [ADR-0031](0031-ai-ports.md) (ports), [ADR-0072](0072-language-model-and-speech-providers.md)
  (self-hosted model server, T38).
- OpenCV ArUco marker detection (`cv2.aruco.ArucoDetector`, OpenCV 4.7 and later, Apache 2.0).
- WebXR Depth Sensing Module (W3C), available in Chrome on Android with ARCore depth support.
- Plan steps: P2.59 (N1), P2.60 (N2), P2.63 (non-box shapes), P2.64 (validated measurements).
