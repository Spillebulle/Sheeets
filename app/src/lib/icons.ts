/**
 * One icon, one meaning, everywhere in the app. Lucide only. An icon that
 * means something here is never used for anything else, and a thing never
 * has two icons. `icons.test.ts` fails on an icon in use that is not in this
 * table, on a row nothing uses, and on the plain pencil and the ticked circle.
 * The same table is in the root CLAUDE.md, "Icons, one meaning each".
 */
export const ICONS: Record<string, { meaning: string }> = {
  // The three ways into a piece, and what they mean wherever they appear.
  BookOpen: { meaning: "Play: open the piece on the stand" },
  FileMusic: { meaning: "Edit: change the piece itself" },
  ListChecks: { meaning: "Check: the doubts and the review of a reading" },
  // Drawing, writing, selecting.
  PenLine: { meaning: "Draw on the page" },
  Music2: { meaning: "Write notes" },
  MousePointer2: { meaning: "Edit's Select: choose notes and bars" },
  Hand: { meaning: "Select a marking" },
  Eraser: { meaning: "Rub out part of a marking" },
  Highlighter: { meaning: "Highlight" },
  Spline: { meaning: "A line or a span" },
  Stamp: { meaning: "A stamp" },
  Type: { meaning: "A text marking" },
  TextCursor: { meaning: "Rename" },
  TextCursorInput: { meaning: "A text marking was changed" },
  // Size and zoom: zoom is never Plus or Minus.
  ZoomIn: { meaning: "Zoom in" },
  ZoomOut: { meaning: "Zoom out" },
  Plus: { meaning: "Add one more, or make a size larger" },
  Minus: { meaning: "Make a size smaller" },
  Scaling: { meaning: "Resize a marking" },
  Maximize: { meaning: "Full screen" },
  Minimize: { meaning: "Leave full screen" },
  Maximize2: { meaning: "Look at one thing larger" },
  // Going and moving.
  ArrowLeft: { meaning: "Back" },
  ArrowRight: { meaning: "Forward, to the next step" },
  ArrowUp: { meaning: "Move up in a list" },
  ArrowDown: { meaning: "Move down in a list" },
  ChevronLeft: { meaning: "Previous page" },
  ChevronRight: { meaning: "Next page, or go into" },
  ChevronUp: { meaning: "Fold a section away" },
  ChevronDown: { meaning: "Open a section" },
  GripVertical: { meaning: "Drag to reorder" },
  Hash: { meaning: "Go to a page or a bar" },
  // Where the music's lines and pages begin (Edit, Bars).
  WrapText: { meaning: "A new line of music begins at this bar" },
  SeparatorHorizontal: { meaning: "A new page of music begins at this bar" },
  CornerLeftUp: { meaning: "Keep bars on the line before" },
  ListRestart: { meaning: "Lay out the lines of the piece again" },
  // Doing and undoing.
  X: { meaning: "Close, or take away" },
  Check: { meaning: "Chosen, or right" },
  Undo2: { meaning: "Undo" },
  Redo2: { meaning: "Redo" },
  RotateCcw: { meaning: "Put back to what it was" },
  RotateCw: { meaning: "Read the original again" },
  ScanSearch: { meaning: "Read the original again with a second engine" },
  Trash2: { meaning: "Delete" },
  Copy: { meaning: "Copy what is selected" },
  CopyPlus: { meaning: "Make another of this" },
  ClipboardPaste: { meaning: "Paste" },
  Scissors: { meaning: "Cut" },
  // History, the record and what was said.
  History: { meaning: "The piece's and the markings' history" },
  ClipboardList: { meaning: "Said and sent: what was said about the piece, and sending it" },
  Send: { meaning: "Send to the developers" },
  TriangleAlert: { meaning: "Open doubts" },
  Info: { meaning: "Details of a piece" },
  // Sound.
  Play: { meaning: "Sound playback only (the triangle)" },
  Square: { meaning: "Stop the sound" },
  Headphones: { meaning: "Listen on the stand" },
  Volume2: { meaning: "Hear one instrument" },
  Metronome: { meaning: "The beat" },
  Piano: { meaning: "Instruments: play the app's sounds live" },
  KeyboardMusic: { meaning: "A MIDI keyboard or controller" },
  Users: { meaning: "Which instruments sound" },
  SlidersHorizontal: { meaning: "How fast, and the rest of the sound" },
  // Panels, settings and menus.
  MoreHorizontal: { meaning: "More" },
  PanelRight: { meaning: "The panel beside the music" },
  Layers: { meaning: "Layers" },
  Eye: { meaning: "Shown" },
  EyeOff: { meaning: "Hidden" },
  Palette: { meaning: "Colour" },
  Settings: { meaning: "The app's settings" },
  Settings2: { meaning: "How the viewer shows a page, for a piece or a set list" },
  // Finding, files and places in the app.
  Search: { meaning: "Search" },
  Library: { meaning: "The library" },
  ListMusic: { meaning: "Set lists" },
  Upload: { meaning: "Upload an original to be read" },
  FileUp: { meaning: "The original to upload" },
  FilePlus2: { meaning: "A new, empty piece" },
  FileInput: { meaning: "Bring in a notation file" },
  Download: { meaning: "Download" },
  LogOut: { meaning: "Sign out" },
};
