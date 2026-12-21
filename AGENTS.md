# Project: Blender After Effects Timeline Add-on

## 1. Overview & Goals
This project is a Blender Add-on that brings an Adobe After Effects-style timeline and animation workflow into Blender for 3D object animation.

Key features to be implemented:
- **AE-Style Timeline Interface**: Vertical layer stack on the left and horizontal time ruler / track view on the right, integrated natively into Blender's workspace.
- **Layer-Based Hierarchy**: 3D objects and items represented as stacked layers with expandable transform properties (*Anchor Point, Position, Scale, Rotation, Opacity*).
- **Keyframe Manipulation**: Diamond-shaped keyframes, in/out duration bars, playhead/CTI scrubbing, box selection, and dragging.
- **Anchor Point System**: Dedicated anchor point manipulation with automatic pivot/matrix compensation without breaking global world coordinates.
- **Integrated Graph Editor**: Toggleable curve view directly inside the timeline for selected keyframes with Bezier handle manipulation.

## 2. Architecture & Tech Stack
- **Target Platform**: Blender 5.x LTS only (no legacy 3.6/4.x backward-compatibility shims required).
- **UI Framework**: Native Blender `gpu` (2D shader pipeline) and `blf` (font rendering) modules via draw handlers (`SpaceView3D.draw_handler_add`).
- **Interaction Model**: Python `Modal Operator` capturing mouse and keyboard events (click, drag, scrub, zoom, pan).
- **Core Engine**:
  - `addon_ae_timeline/`: Root add-on package.
    - `core/`: State management, time/frame conversion, anchor point math, keyframe mapping.
    - `ui/`: GPU 2D batching, primitives, fonts, layout, color palette.
    - `operators/`: Modal operator for timeline canvas and registration helpers.
    - `properties/`: Blender custom properties (`bpy.props`) for timeline settings.

## 3. Conventions & Rules
- **Commit Messages**: Conventional Commits are **mandatory** with a strict **scope** requirement:
  Format: `<type>(<scope>): <description>`
  Examples:
  - `feat(core): initialize add-on structure and registration`
  - `feat(ui): implement 2d gpu timeline canvas and playhead`
  - `fix(timeline): correct frame conversion math on high-dpi displays`
  - `docs(agents): update agent documentation and architecture roadmap`
  - The `<description>` **must be an imperative sentence** (command form), e.g. `add`, `fix`, `limit`, `remove`, `implement`. Do not use past tense (`added`) or noun phrases (`handle clamp`).
    - Good: `fix(graph): limit handle drag to the neighbouring keyframes`
    - Bad: `fix(graph): handle clamp fixed` / `fix(graph): handles limit`
  - Split commits per feature/fix so descriptions do not pile up in one commit.
- **Pull Requests**: never push directly to `main`. Use one branch and one pull request per feature/fix.
- **Communication Style**:
  - Bahasa Indonesia dalam percakapan.
  - Gunakan panggilan "Aku/Kamu".
- **Code Cleanliness**:
  - Proper separation of concerns (UI drawing separated from business logic).
  - Safe GPU resource cleanup in draw handlers and modal operators.
- **UI Reference Rule**:
  - Whenever the user describes a new UI element or layout without attaching a reference screenshot, remind them to provide a UI reference image before implementing it.
