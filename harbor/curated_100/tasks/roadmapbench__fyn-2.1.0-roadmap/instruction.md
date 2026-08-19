# Cross-Platform GUI Toolkit Enhancement Roadmap

## Overview

This library is a cross-platform GUI toolkit for building native applications in Go. It provides a widget set, layout system, data binding framework, and theme engine that abstract away platform-specific details, enabling developers to write a single codebase that runs on desktop and mobile.

---

## Goals

Our primary goal for this release is to introduce a **rich text rendering system** with first-class Markdown support. The new `RichText` widget provides a segment-based architecture where each portion of text (headings, emphasis, code blocks, hyperlinks, lists) is represented as a typed segment object with its own style and behavior. A built-in Markdown parser converts standard Markdown strings directly into these segments, making it trivial to embed rich formatted content in applications.

Alongside the rich text system, we plan to add a **`DocTabs` container** for multi-document interfaces and a **`CheckGroup` widget** for multi-selection checkbox lists. These are the two most-requested new UI components and complete the widget catalog for common application patterns.

We also plan several independent improvements: extending the **data binding** framework with URI and generic untyped value bindings, adding **programmatic scroll control** (`ScrollTo`, `ScrollToBottom`, `ScrollToTop`) to the `List`, `Table`, and `Tree` collection widgets, introducing a **selection color** to the theme system with heading/sub-heading text sizes, adding **checked and disabled states** to menu items, a **time format validator**, and a **`TabWidth`** field to `TextStyle` for controlling tab rendering.

The following capabilities are planned for this release:

- **Target 1: RichText Widget & Markdown Parser** — A segment-based rich text widget with built-in Markdown parsing
- **Target 2: DocTabs Container** — A document-oriented tab container with create/close/intercept callbacks
- **Target 3: CheckGroup Widget** — A multi-select checkbox group with horizontal/vertical layout
- **Target 4: Data Binding Enhancements** — URI and generic untyped value binding types
- **Target 5: Collection Scroll Functions** — Programmatic scroll control for List, Table, and Tree
- **Target 6: Theme, Menu & Validation Additions** — Selection color, heading sizes, menu item states, time validation, and tab width

---

## Target 1: RichText Widget & Markdown Parser

The existing text rendering in the toolkit is limited to a single style per widget. Applications that need to display mixed-style content — documentation, changelogs, help text — currently have to compose multiple label widgets manually, which is fragile and cannot handle inline formatting. We need a first-class rich text widget that can render segments of different styles (bold, italic, code, headings, links, lists) within a single widget, and a Markdown parser that makes it easy to populate such a widget from standard Markdown strings.

A typical usage looks like: create a `RichText` from a Markdown string using `NewRichTextFromMarkdown("# Title\n\nSome *emphasized* text")`, and the widget automatically renders each segment with the correct style. Individual segments can also be constructed programmatically for dynamic content.

### Requirements

1. **`RichTextSegment` interface** — defined in `widget` package. Every segment type must implement this interface:
   - `Inline() bool` — returns whether this segment can appear inline within other elements, or creates its own block
   - `Textual() string` — returns the plain text content of the segment
   - `Visual() fyne.CanvasObject` — returns the canvas object for rendering this segment
   - `Update(fyne.CanvasObject)` — updates an existing canvas object with current segment data
   - `Select(pos1, pos2 fyne.Position)` — marks a text region as selected
   - `SelectedText() string` — returns the currently selected text
   - `Unselect()` — clears any selection

2. **`RichTextBlock` interface** — extends `RichTextSegment` for segments that contain child segments:
   - `Segments() []RichTextSegment` — returns the child segments

3. **`RichTextStyle` struct** — controls the visual presentation of a `TextSegment`:
   - `Alignment fyne.TextAlign` — text alignment
   - `ColorName fyne.ThemeColorName` — theme color for the text
   - `Inline bool` — whether this style is inline or block-level
   - `SizeName fyne.ThemeSizeName` — theme size name for font size
   - `TextStyle fyne.TextStyle` — bold/italic/monospace flags

4. **Predefined style constants** — each is a `RichTextStyle` variable:
   - `RichTextStyleBlockquote` — indented blockquote (block-level, italic)
   - `RichTextStyleCodeBlock` — code block (block-level, monospace)
   - `RichTextStyleCodeInline` — inline code (inline, monospace)
   - `RichTextStyleEmphasis` — emphasized text (inline, italic)
   - `RichTextStyleHeading` — heading (block-level, bold, `SizeNameHeadingText`)
   - `RichTextStyleInline` — standard inline text
   - `RichTextStyleParagraph` — standard paragraph text (block-level)
   - `RichTextStylePassword` — obscured password text (inline)
   - `RichTextStyleStrong` — strong emphasis (inline, bold)
   - `RichTextStyleSubHeading` — sub-heading (block-level, bold, `SizeNameSubHeadingText`)

5. **Concrete segment types**:
   - `TextSegment` — carries a `Text string` and `Style RichTextStyle`. `Inline()` returns `Style.Inline`.
   - `HyperlinkSegment` — carries `Alignment fyne.TextAlign`, `Text string`, `URL *url.URL`. Always inline.
   - `ListSegment` — carries `Items []RichTextSegment` and `Ordered bool`. Block-level. Implements `RichTextBlock` via `Segments()` returning `Items`. Unordered lists render bullet `•` prefixes; ordered lists render `1.`, `2.`, etc.
   - `ParagraphSegment` — carries `Texts []RichTextSegment`. Block-level. Implements `RichTextBlock` via `Segments()` returning `Texts`.
   - `SeparatorSegment` — a horizontal rule. Block-level.

6. **`RichText` widget** — in `widget` package:
   - Fields: `Segments []RichTextSegment`, `Wrapping fyne.TextWrap`, `Scroll widget.ScrollDirection`
   - `NewRichText(segments ...RichTextSegment) *RichText` — creates a RichText from explicit segments
   - `NewRichTextWithText(text string) *RichText` — creates a RichText with a single paragraph-style TextSegment
   - `String() string` — returns the concatenated plain text of all segments
   - `CreateRenderer() fyne.WidgetRenderer`, `MinSize() fyne.Size`, `Refresh()`, `Resize(fyne.Size)` — standard widget methods

7. **Markdown parser**:
   - `NewRichTextFromMarkdown(content string) *RichText` — parses a Markdown string and returns a populated RichText widget
   - `(*RichText).ParseMarkdown(content string)` — replaces the widget's segments with those parsed from the given Markdown string
   - Supported Markdown elements and their resulting segment types:
     - `# Heading` → `TextSegment` with `RichTextStyleHeading`; blank heading (`# `) produces no segment
     - `## Sub-heading` → `TextSegment` with `RichTextStyleSubHeading`
     - `*text*` or `_text_` → `TextSegment` with `RichTextStyleEmphasis`
     - `**text**` → `TextSegment` with `RichTextStyleStrong`
     - `` `code` `` → `TextSegment` with `RichTextStyleCodeInline`
     - Fenced code block (`` ``` `` or `~~~`) → `TextSegment` with `RichTextStyleCodeBlock` (content without language tag)
     - `> quote` → `TextSegment` with `RichTextStyleBlockquote`
     - `[title](url)` → `HyperlinkSegment` with `Text` and parsed `URL`
     - `* item` / `- item` → `ListSegment` with `Ordered=false`, each item wrapped in a `ParagraphSegment`
     - `1. item` → `ListSegment` with `Ordered=true`
     - `---` → `SeparatorSegment`
     - Plain paragraphs → `TextSegment` with `RichTextStyleParagraph` (block) or `RichTextStyleInline` (when followed by soft line break)
     - A single newline within a paragraph is a soft line break (segments stay inline); a double newline starts a new paragraph (segments become block-level)
     - Error recovery: an unclosed inline code span (single backtick with no matching closing backtick) is treated as a literal `TextSegment` with `RichTextStyleParagraph`. An unclosed fenced code block (opening `` ``` `` or `~~~` with no closing fence) produces no segments.

---

## Target 2: DocTabs Container

The existing `AppTabs` container is designed for application-level navigation with a fixed set of tabs. However, many applications need a document-oriented tab interface where users can open, close, and create new tabs dynamically — like browser tabs or editor tabs. We need a `DocTabs` container that supports dynamic tab management with callbacks for create, close, select, and unselect events.

A typical usage: create tabs with `container.NewDocTabs(tab1, tab2)`, wire up `OnSelected` and `OnClosed` callbacks, and users can interact with the tab bar to switch, close, or create new document tabs.

### Requirements

1. **`DocTabs` struct** — in `container` package, embeds `widget.BaseWidget`:
   - `Items []*TabItem` — the current tabs
   - `CreateTab func() *TabItem` — called when the "create" button is tapped; if nil, no create button is shown
   - `CloseIntercept func(*TabItem)` — called instead of closing a tab, allowing the app to prompt for save
   - `OnClosed func(*TabItem)` — called after a tab has been closed
   - `OnSelected func(*TabItem)` — called when a tab becomes active
   - `OnUnselected func(*TabItem)` — called when a tab loses focus

2. **Constructor**: `NewDocTabs(items ...*TabItem) *DocTabs` — creates a new DocTabs; if no items are provided, `SelectedIndex()` returns `-1` and `Selected()` returns `nil`

3. **Selection methods**:
   - `Selected() *TabItem` — returns the currently selected tab (nil if empty)
   - `SelectedIndex() int` — returns index of current tab (-1 if empty)
   - `Select(item *TabItem)` — selects the given tab; if the item is not in `Items`, this is a no-op
   - `SelectIndex(index int)` — selects the tab at the given index

4. **Tab management**:
   - `Append(item *TabItem)` — adds a tab to the end
   - `Remove(item *TabItem)` — removes a tab by reference
   - `RemoveIndex(index int)` — removes the tab at the given index; if the removed tab was selected, the selection moves to the nearest valid index (or -1 if empty)
   - `SetItems(items []*TabItem)` — replaces all tabs
   - `SetTabLocation(l TabLocation)` — sets the tab bar position

5. **Callback behavior**:
   - When a new tab is selected, `OnUnselected` fires for the old tab, then `OnSelected` fires for the new tab
   - Selecting an item not in `Items` does not fire any callback
   - `Select` on the already-selected tab does not fire callbacks

6. **Content visibility**: Only the currently selected tab's `Content` should be visible; all other tabs' `Content` should be hidden. This must be maintained during rendering and refresh.

7. **Standard widget methods**: `CreateRenderer`, `MinSize`, `Hide`, `Show`. An empty `DocTabs` (no items) has a `MinSize` with `Width = 0` and `Height = 4*theme.Padding() + theme.IconInlineSize()` (the tab bar's own minimum height).

8. **Empty state**: An empty `DocTabs{}` (zero value) must not crash when `CreateRenderer` is called and must report `SelectedIndex() == -1`, `Selected() == nil`.

---

## Target 3: CheckGroup Widget

Radio buttons allow single selection from a list of options, but there is no equivalent for multi-selection. We need a `CheckGroup` widget that presents a list of labeled checkboxes, allows multiple selections, and supports horizontal or vertical layout with enable/disable states.

A typical usage: create a group with `widget.NewCheckGroup([]string{"A", "B", "C"}, callback)`, and the user can check/uncheck any combination. The `Selected` slice reflects the current state.

### Requirements

1. **`CheckGroup` struct** — in `widget` package, embeds `DisableableWidget`:
   - `Horizontal bool` — if true, options are laid out horizontally instead of vertically
   - `Required bool` — if true, at least one option must remain selected (toggling the last checked item is a no-op)
   - `OnChanged func([]string)` — called when the selection changes, receives the current set of selected options
   - `Options []string` — the list of option labels
   - `Selected []string` — the currently selected option labels

2. **Constructor**: `NewCheckGroup(options []string, changed func([]string)) *CheckGroup`

3. **Methods**:
   - `Append(option string)` — adds a new option to the end of the list; a disabled CheckGroup appends the option in disabled state
   - `SetSelected(options []string)` — programmatically sets which options are checked
   - `Refresh()` — updates the rendered state
   - `CreateRenderer() fyne.WidgetRenderer`, `MinSize() fyne.Size` — standard widget methods

4. **Selection behavior**:
   - Tapping (or pressing space on a focused item) toggles the individual option
   - When `Required` is true and only one option is selected, attempting to unselect it does nothing
   - Selection order is preserved: toggling `B` then `A` gives `Selected = ["B", "A"]`

5. **Disable/Enable**: When disabled, all checkboxes are visually dimmed and non-interactive. Re-enabling restores focus state.

---

## Target 4: Data Binding Enhancements

The data binding framework currently supports primitive types (Bool, Float, Int, String, etc.) but lacks support for URI values and for arbitrary user-defined types. We plan to add two new binding categories: a `URI` binding for `fyne.URI` values and an `Untyped` binding for `interface{}` values that can wrap any Go type.

### Requirements

1. **URI Binding** — in `data/binding` package:
   - `URI` interface: `Get() (fyne.URI, error)`, `Set(fyne.URI) error`; embeds `DataItem`
   - `ExternalURI` interface: adds `Reload() error`; embeds `URI`
   - `NewURI() URI` — creates an internally managed URI binding (initial value is nil)
   - `BindURI(v *fyne.URI) ExternalURI` — creates a binding backed by an external `*fyne.URI` pointer
   - Listeners are notified on `Set` only when the new value differs from the old one (deduplication)
   - After `Reload()`, listeners are notified only if the external value has changed since the last read

2. **Untyped Binding** — in `data/binding` package:
   - `Untyped` interface: `Get() (interface{}, error)`, `Set(interface{}) error`; embeds `DataItem`
   - `ExternalUntyped` interface: adds `Reload() error`; embeds `Untyped`
   - `NewUntyped() Untyped` — creates an internally managed untyped binding
   - `BindUntyped(v interface{}) ExternalUntyped` — creates a binding backed by an external value. `v` must be a pointer (e.g. `*MyStruct`) wrapped in `interface{}`; `Set` writes the new value back to the pointed-to variable via reflection, and `Reload` re-reads the current value from the pointer.

3. **Trigger-only-when-changed semantics**: Both URI and Untyped bindings must only notify listeners when the stored value actually changes. Repeated calls to `Set` with the same value must not trigger additional notifications. `Reload()` on an external binding must only trigger if the external value has changed.

---

## Target 5: Collection Scroll Functions

The `List`, `Table`, and `Tree` widgets currently only scroll in response to user interaction or selection. Applications often need to programmatically scroll to a specific item — for example, scrolling to the bottom of a log list, or jumping to a search result in a table. We need `ScrollTo`, `ScrollToBottom`, and `ScrollToTop` methods (plus directional variants for Table), along with `UnselectAll` for clearing selection state.

### Requirements

1. **`List` additions** (in `widget` package):
   - `ScrollTo(id ListItemID)` — scrolls to make the item with the given ID visible using a minimum-scroll strategy (same as the existing `Select` method): if the item is above the viewport, align its top edge to the viewport top; if it is below, align its bottom edge to the viewport bottom; if already visible, do nothing. No-op if ID is out of range.
   - `ScrollToBottom()` — scrolls to the last item (equivalent to `ScrollTo` with the last valid item ID)
   - `ScrollToTop()` — scrolls to the first item
   - `UnselectAll()` — clears all selected items and fires `OnUnselected` for each

2. **`Table` additions** (in `widget` package):
   - `ScrollTo(id TableCellID)` — scrolls to make the given cell visible
   - `ScrollToBottom()` — scrolls to the last row
   - `ScrollToTop()` — scrolls to the first row
   - `ScrollToLeading()` — scrolls to the first column (leftmost in LTR)
   - `ScrollToTrailing()` — scrolls to the last column
   - `UnselectAll()` — clears all selected cells and fires `OnUnselected` for each

3. **`Tree` additions** (in `widget` package):
   - `ScrollTo(uid TreeNodeID)` — scrolls to make the given node visible
   - `ScrollToBottom()` — scrolls to the last visible node
   - `ScrollToTop()` — scrolls to the first node
   - `UnselectAll()` — clears all selected nodes and fires `OnUnselected` for each

---

## Target 6: Theme, Menu & Validation Additions

Several independent improvements round out this release. The theme system gains a **selection color** for highlighted items, along with heading and sub-heading text sizes. **Menu items** gain checked and disabled states. A **time validator** is added to the validation package. And `TextStyle` gains a **tab width** field.

### Requirements

1. **Theme additions** (in `theme` package):
   - `ColorNameSelection` constant (`fyne.ThemeColorName` = `"selection"`) — the theme color name for selection highlights
   - `SelectionColor() color.Color` — returns the current theme's selection color
   - `SizeNameHeadingText` constant (`fyne.ThemeSizeName` = `"headingText"`) — the theme size name for heading text, default 24
   - `SizeNameSubHeadingText` constant (`fyne.ThemeSizeName` = `"subHeadingText"`) — the theme size name for sub-heading text, default 18
   - `TextHeadingSize() float32` — returns the heading text size from the current theme
   - `TextSubHeadingSize() float32` — returns the sub-heading text size from the current theme

2. **MenuItem enhancements** (in root `fyne` package, `menu.go`):
   - `Checked bool` field — when true, a check mark icon is displayed alongside the menu item
   - `Disabled bool` field — when true, the menu item is visually dimmed and non-interactive (tapping does nothing)
   - `IsQuit bool` field — marks this item as the application quit action

3. **Time validation** (in `data/validation` package):
   - `NewTime(format string) fyne.StringValidator` — creates a validator that checks whether a string can be parsed using Go's `time.Parse` with the given format layout (e.g., `"2006-01-02"` for date, `"15:04"` for time). Returns nil for valid input, an error for invalid input.

4. **TextStyle.TabWidth** (in root `fyne` package, `text.go`):
   - `TabWidth int` field on `TextStyle` struct — specifies the width of tab characters in spaces. Default (zero value) means the toolkit's default tab rendering.

---

## Completion Criteria

- All new types, interfaces, and functions are importable from their documented packages
- Existing APIs remain unchanged (backward compatibility)
- Markdown parser correctly handles headings, emphasis, strong, code (inline and block), blockquotes, hyperlinks, ordered and unordered lists, separators, and paragraphs
- DocTabs selection, removal, and callback semantics work correctly including edge cases (empty state, invalid selection)
- CheckGroup multi-selection with Required constraint behaves correctly
- Data bindings deduplicate notifications (only fire on actual value change)
- Collection scroll methods correctly position the viewport
- Theme functions return valid colors and sizes
