# Cross-Platform GUI Toolkit Development Roadmap

## Overview

This library is a cross-platform GUI toolkit for Go that enables developers to build native applications for desktop, mobile, and web from a single codebase. Its development focuses on expanding the widget set, improving platform integration, and adding developer-friendly features that reduce boilerplate.

---

## Goals

Our primary goal for this release is to introduce **internationalization (i18n) support** — a foundational capability that allows applications built with this toolkit to display text in multiple languages. This includes a new `lang` package for translation management, a `Locale` type for locale representation, and integration hooks so that built-in widgets can surface translated strings. i18n is the strategic centerpiece of this version: it touches the core framework and enables all future localization work.

In parallel, we plan to deliver several independent improvements: new container types for in-app window management and theme scoping, an activity indicator widget, undo/redo support for text entries, enhancements to existing widgets (slider disable/enable, text grid styling, collection widget scroll control), a flexible padding layout, and new data binding conversion utilities. These are self-contained features that can be implemented in any order, though i18n should be tackled first as the most architecturally significant addition.

The following capabilities are planned for this release:

- **Target 1: Internationalization Support** — Enable applications to display translated text in multiple languages
- **Target 2: Window Management Containers** — Provide in-app window-like containers for complex UI layouts
- **Target 3: Entry Undo/Redo** — Add undo and redo capability to text entry widgets
- **Target 4: Widget Enhancements** — Expand existing widgets with new functionality (activity indicator, slider disable, text styling, rich text append, form orientation)
- **Target 5: Collection Widget Improvements** — Add scroll control and display options to list, table, and grid widgets
- **Target 6: Custom Padded Layout** — A layout with independent per-side padding control
- **Target 7: Data Binding Enhancements** — Add type conversion bindings and list removal operations

---

## Target 1: Internationalization Support

Applications built with this toolkit currently have no built-in mechanism for translating user-facing text. Developers who want to support multiple languages must implement their own translation layer. This release introduces a `lang` package that provides a complete i18n solution: loading translations from JSON resources, looking up translated strings by the user's locale, and supporting plural forms.

The system works as follows: developers load JSON translation files (keyed by message ID, with values being either a simple string or an object with plural forms like `"one"` and `"other"`). At runtime, the library detects the user's system locale and selects the best matching translation. If no translation is found, the input string is returned as-is (fallback behavior). Template interpolation is supported using Go template syntax (`{{.FieldName}}`), with data provided as either a struct or a map.

A typical usage: load an English translation resource with `AddTranslations(resource)`, then call `L("Hello")` to get the translated string. For plurals, call `N("Apple", 2)` to get "Apples" (assuming the translation defines `"one": "Apple"` and `"other": "Apples"`).

### Requirements

1. **`Locale` type** (defined at the top-level package, importable from the framework root):
   - `type Locale string` — represents a user's locale with language, region, and script components (format: `"en"`, `"fr-FR"`, or `"en-US-Latn"`)
   - `LanguageString() string` — returns the locale without the script portion (e.g., `"en"` or `"fr-FR"`). If the locale has fewer than two `-` separators, returns the full locale string. Otherwise strips the last `-segment`.
   - `String() string` — returns the complete locale as a standard string

2. **`lang` package** (new package providing translation functions):
   - `AddTranslations(r fyne.Resource) error` — loads a JSON translation resource. The locale is inferred from the resource name (e.g., a resource named `"en.json"` loads English translations). Returns nil on success.
   - `AddTranslationsForLocale(data []byte, l fyne.Locale) error` — loads JSON translation data for an explicitly specified locale. Returns nil on success.
   - `AddTranslationsFS(fs embed.FS, dir string) error` — loads all JSON translation files from an embedded filesystem directory. Each file's locale is inferred from its filename.
   - `Localize(in string, data ...any) string` — translates the input string using the current locale. If `data` is provided (a struct or map), template placeholders like `{{.FieldName}}` are interpolated. Returns the input string unchanged if no translation is found.
   - `LocalizePlural(in string, count int, data ...any) string` — plural-aware translation. The `count` parameter determines which plural form to use (e.g., `"one"` for count=1, `"other"` for count≥2 in English). Returns the input string if no plural translation is found.
   - `LocalizeKey(key, fallback string, data ...any) string` — translates by an explicit message key rather than the string itself. Returns `fallback` if the key is not found.
   - `LocalizePluralKey(key, fallback string, count int, data ...any) string` — plural-aware translation by explicit key. Returns `fallback` if the key is not found.
   - **Convenience aliases**: `L = Localize`, `N = LocalizePlural`, `X = LocalizeKey`, `XN = LocalizePluralKey` (package-level variables)
   - `SystemLocale() fyne.Locale` — returns the user's primary system locale, detected from the operating system
   - Internal helper `setupLang(locale string)` — an unexported function that reconfigures the package's internal localizer to resolve translations for the specified locale string, bypassing system locale detection. This is used by tests to ensure deterministic locale behavior.

3. **Translation JSON format**: Each key maps to either a string (simple translation) or an object with plural forms:
   ```json
   {
     "Hello": "Bonjour",
     "Apple": { "one": "Pomme", "other": "Pommes" }
   }
   ```

4. **Locale matching**: The system should select the closest supported translation for the user's system locale using standard language matching (BCP 47 / IETF). If an exact match is unavailable, the best approximate match is used.

---

## Target 2: Window Management Containers

Complex applications sometimes need to present multiple document views or tool panels within a single application window, similar to a multi-document interface (MDI). Currently, the toolkit has no built-in support for this pattern. This release introduces three new container types: `InnerWindow` for individual window-like panels, `MultipleWindows` for managing a collection of inner windows, and `ThemeOverride` for applying a different theme to a subtree of widgets.

A typical usage: create several `InnerWindow` instances with titles and content, add them to a `MultipleWindows` container, and display the result. Users can drag, resize, minimize, maximize, and close inner windows interactively. To apply a different theme to a group of widgets, wrap them in a `ThemeOverride`.

### Requirements

1. **`InnerWindow`** (in the `container` package):
   - `NewInnerWindow(title string, content fyne.CanvasObject) *InnerWindow` — creates a new inner window with a title bar containing close, minimize, and maximize buttons, a draggable title label, and the given content below it
   - Exported fields:
     - `CloseIntercept func()` — if set, called instead of the default close behavior (hiding the window) when the close button is tapped
     - `OnDragged func(*fyne.DragEvent)` — callback when the window is dragged
     - `OnResized func(*fyne.DragEvent)` — callback when the window is resized via the corner handle
     - `OnMinimized func()` — callback when minimize button is tapped
     - `OnMaximized func()` — callback when maximize button is tapped
     - `OnTappedBar func()` — callback when the title bar is tapped
     - `OnTappedIcon func()` — callback when the icon is tapped
     - `Icon fyne.Resource` — optional icon displayed in the title bar
   - `Close()` — hides the window (or calls `CloseIntercept` if set)
   - `SetContent(obj fyne.CanvasObject)` — replaces the window's content
   - `SetPadded(pad bool)` — toggles padding around the content. When padded (default), content has standard padding; when unpadded, content fills the available space with no padding
   - `SetTitle(title string)` — updates the title bar text
   - `MinSize()` returns a size that accounts for the title bar buttons, label height, and padding. Height = `buttonMinHeight + labelMinHeight + theme.Padding()*4` (one padding above and below the title bar, one padding above and below the content). Width must accommodate at least 3 title bar buttons plus padding between them. A longer title does NOT increase the minimum width (title truncates).
   - Embeds `widget.BaseWidget`

2. **`MultipleWindows`** (in the `container` package):
   - `NewMultipleWindows(wins ...*InnerWindow) *MultipleWindows` — creates a container managing zero or more inner windows with drag, resize, and stacking behavior
   - Exported field: `Windows []*InnerWindow`
   - `Add(w *InnerWindow)` — appends a window and refreshes the display
   - When a window's `OnDragged` fires, the window's position updates by the drag delta
   - When a window's title bar is tapped, that window is raised to the top of the stacking order
   - Embeds `widget.BaseWidget`

3. **`ThemeOverride`** (in the `container` package):
   - `NewThemeOverride(obj fyne.CanvasObject, th fyne.Theme) *ThemeOverride` — wraps content with a custom theme applied to all child widgets
   - Exported fields: `Content fyne.CanvasObject`, `Theme fyne.Theme`
   - On `Refresh()`, re-applies the theme override to all children (including dynamically added ones)
   - Embeds `widget.BaseWidget`

---

## Target 3: Entry Undo/Redo

Text entry widgets currently have no built-in undo/redo support. Users who make mistakes while typing must manually retype text. This release adds undo and redo methods to the `Entry` widget, along with corresponding shortcut types that integrate with the toolkit's keyboard shortcut system.

A typical usage: a user types text into an entry, makes a mistake, and calls `entry.Undo()` (or presses Ctrl+Z) to revert the last typing action. They can then call `entry.Redo()` (or press Ctrl+Y) to re-apply the undone change. The undo stack groups related keystrokes (consecutive character insertions are treated as a single undoable action). `SetText()` clears the undo history.

### Requirements

1. **`Entry` methods** (in the `widget` package):
   - `Undo()` — reverts the last modifying user action (character insertion or deletion). If there is nothing to undo, this is a no-op.
   - `Redo()` — re-applies the last undone action. If there is nothing to redo, this is a no-op.
   - The undo stack should merge consecutive single-character insertions into one undoable action (so undoing after typing "hello" reverts the entire word, not individual characters)
   - `SetText()` clears the undo/redo history

2. **Shortcut types** (defined at the top-level package):
   - `ShortcutUndo struct{}` — implements `KeyboardShortcut` with `Key() = KeyZ`, `Mod() = KeyModifierShortcutDefault`, `ShortcutName() = "Undo"`
   - `ShortcutRedo struct{}` — implements `KeyboardShortcut` with `Key() = KeyY`, `Mod() = KeyModifierShortcutDefault`, `ShortcutName() = "Redo"`
   - Both should satisfy the `KeyboardShortcut` interface

3. **Integration**: The Entry widget should handle `ShortcutUndo` and `ShortcutRedo` via `TypedShortcut`, calling `Undo()` and `Redo()` respectively.

---

## Target 4: Widget Enhancements

As the toolkit matures, several existing widgets need additional capabilities that users frequently request. This target addresses common gaps: a loading indicator for background operations, disabling sliders in conditional forms, richer text styling in terminal-style grids, better control over hyperlink presentation, incremental content in rich text views, and responsive form layouts for mobile.

### Requirements

1. **Activity Indicator** (new widget in the `widget` package):
   Applications often need to show users that a background operation is in progress without a specific completion percentage. The activity indicator provides a simple animated spinner for this purpose.
   - `NewActivity() *Activity` — creates a new activity indicator widget that shows an animated spinner
   - `Start()` — begins the animation
   - `Stop()` — stops the animation
   - `MinSize()` — returns the minimum size for the widget
   - The widget embeds `BaseWidget` and implements `fyne.Widget`
   - When started, the widget should show a visually changing animation; when stopped, the display should remain static

2. **Slider Disable/Enable** (in the `widget` package):
   Sliders in forms or configuration panels may need to be temporarily disabled when certain conditions make adjustment inappropriate (e.g., a dependent option is toggled off).
   - `Slider.Disable()` — disables the slider, preventing user interaction
   - `Slider.Enable()` — re-enables the slider
   - `Slider.Disabled() bool` — returns whether the slider is currently disabled
   - When disabled: `Tapped`, `Dragged`, and `TypedKey` events should have no effect (OnChanged is not called)
   - The `Slider` type should satisfy the `fyne.Disableable` interface

3. **TextGrid Style Support** (in the `widget` package):
   Terminal emulators and code viewers built on TextGrid need to render bold, italic, or underlined text for syntax highlighting or emphasis.
   - The `TextGridStyle` interface gains a new method: `Style() fyne.TextStyle` — returns the text style (bold, italic, etc.) for a cell
   - `CustomTextGridStyle` struct gains a new field: `TextStyle fyne.TextStyle` — allows setting bold, italic, underline on individual cells
   - `CustomTextGridStyle.Style()` returns the `TextStyle` field value
   - The renderer should apply bold, italic, and underline styling to individual TextGrid cells based on their style

4. **Hyperlink Truncation and Size** (in the `widget` package):
   Hyperlinks in constrained layouts may overflow their containers, and different contexts (headings, captions) call for different text sizes.
   - `Hyperlink.Truncation fyne.TextTruncation` — new field controlling text truncation mode (clip or ellipsis)
   - `Hyperlink.SizeName fyne.ThemeSizeName` — new field controlling the text size via a theme size name. Defaults to the standard text size when empty.

5. **RichText AppendMarkdown** (in the `widget` package):
   Streaming or incremental content scenarios (such as chat interfaces or live documentation) need to append markdown to an existing RichText widget without replacing its full content.
   - `RichText.AppendMarkdown(content string)` — parses the given markdown string and appends the resulting segments to the widget's existing content, then refreshes. This is intended for appending complete markdown documents or standalone fragments.

6. **Form Orientation** (in the `widget` package):
   On mobile devices with limited horizontal space, placing labels above fields rather than beside them improves usability. An adaptive mode can switch automatically based on device orientation.
   - New type `Orientation int` with constants:
     - `Horizontal Orientation = 0` — labels beside fields (default)
     - `Vertical Orientation = 1` — labels above fields
     - `Adaptive Orientation = 2` — switches based on device orientation (vertical on portrait mobile, horizontal otherwise)
   - `Form.Orientation Orientation` — new field controlling the form layout direction

---

## Target 5: Collection Widget Improvements

Applications that display large data sets in lists, tables, and grids often need precise scroll position control (e.g., "remember scroll position" or "scroll to a specific item") and the ability to customize visual separators. This target adds programmatic scroll APIs, separator toggles, and a column count query to the collection widgets.

A typical usage: call `list.ScrollToOffset(offset)` to restore a previously saved scroll position, or query `grid.ColumnCount()` to determine how many columns are visible at the current width.

### Requirements

1. **List widget enhancements** (in the `widget` package):
   Developers need to save and restore scroll positions and optionally hide visual separators for a cleaner look.
   - `List.HideSeparators bool` — new field. When `true`, separator lines between list rows are not drawn.
   - `List.ScrollToOffset(offset float32)` — scrolls the list to the given vertical offset position. The offset is clamped: negative values become 0, values beyond content height are clamped to the maximum scrollable position. If the viewport is larger than the content (no scrolling needed), this is a no-op.
   - `List.GetScrollOffset() float32` — returns the current vertical scroll offset position.

2. **Table widget enhancement** (in the `widget` package):
   Tables also benefit from the ability to hide separators for use cases where cell boundaries should be visually minimal.
   - `Table.HideSeparators bool` — new field. When `true`, separator lines between table cells are not drawn.

3. **GridWrap widget enhancement** (in the `widget` package):
   Grid-based layouts that adapt to available width need to query the current column count for custom item positioning or responsive behavior.
   - `GridWrap.ColumnCount() int` — returns the number of columns currently displayed, computed as `floor((widgetWidth + padding) / (itemWidth + padding))`, minimum 1. The result is cached until the widget is resized.

---

## Target 6: Custom Padded Layout

The existing `PaddedLayout` applies uniform padding on all sides. Sometimes developers need different padding values per side (e.g., more padding at the top than the bottom). This release adds a `CustomPaddedLayout` that accepts independent padding values for each side.

A typical usage: `NewCustomPaddedLayout(10, 5, 20, 20)` creates a layout with 10px top, 5px bottom, 20px left, 20px right padding.

### Requirements

1. **`CustomPaddedLayout`** (in the `layout` package):
   - `NewCustomPaddedLayout(padTop, padBottom, padLeft, padRight float32) fyne.Layout` — creates a new layout with per-side padding
   - Exported struct fields: `TopPadding`, `BottomPadding`, `LeftPadding`, `RightPadding float32`
   - `Layout(objects []fyne.CanvasObject, size fyne.Size)` — positions all visible children at `(LeftPadding, TopPadding)` with size `(width - LeftPadding - RightPadding, height - TopPadding - BottomPadding)`
   - `MinSize(objects []fyne.CanvasObject) fyne.Size` — returns the largest child's minimum size plus the sum of left+right padding (width) and top+bottom padding (height). Invisible children are skipped.

---

## Target 7: Data Binding Enhancements

When different parts of the UI bind to the same underlying value but in different types — for example, an integer in a model displayed as a float in a slider — developers must write manual synchronization code. Similarly, list bindings support `Append` but lack a `Remove` method, making it cumbersome to manage dynamic lists that shrink. This target adds type-converting bindings and a list removal operation.

A typical usage: `IntToFloat(intBinding)` creates a `Float` binding backed by the original `Int`, with changes propagating bidirectionally. For lists, `stringList.Remove("item")` removes the first occurrence of the value.

### Requirements

1. **Type conversion bindings** (in the `data/binding` package):
   To bridge an integer data source to a float-consuming widget without manual glue code, the following conversion bindings are needed.
   - `IntToFloat(val Int) Float` — creates a binding that wraps an `Int` binding as a `Float`. Reading converts int to float64; writing converts float64 to int by truncation (`int(val)`). Changes propagate bidirectionally.
   - `FloatToInt(v Float) Int` — creates a binding that wraps a `Float` binding as an `Int`. Reading truncates float64 to int; writing converts int to float64. Changes propagate bidirectionally.

2. **List binding `Remove` method** (in the `data/binding` package):
   Dynamic list UIs that allow item deletion need a way to remove values from list bindings without index-based manipulation.
   - All typed list binding interfaces (`BoolList`, `BytesList`, `FloatList`, `IntList`, `RuneList`, `StringList`, `UntypedList`) gain a `Remove(value T) error` method
   - `Remove` finds the first occurrence of the given value in the list and removes it
   - If the list is empty or the value is not found, `Remove` is a no-op and returns nil
   - After removal, listeners are notified of the change

---

## Completion Criteria

- All new types, functions, and methods are importable from their documented packages
- Existing APIs remain unchanged (backward compatibility)
- The `lang` package correctly handles translation loading, locale detection, and string interpolation
- New container types support creation, content management, and basic interaction
- Entry undo/redo correctly reverts and re-applies typing actions
- All widget enhancements function as specified
- Collection widget scroll and display APIs work correctly
- Custom padded layout positions children with the specified per-side padding
- Data binding conversions propagate changes bidirectionally
