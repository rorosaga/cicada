import Foundation

/// Meaning index 2 — the words for a recording or video the person adds to search (`MediaFileIndexer`). DR-59:
/// sentence case, plain verbs. Provider-neutral (owner 2026-09-30): the step is described ("on this Mac"), never a
/// framework's or a model's name. One toast per drop, the existing toast — no new visual pattern.
extension Copy {
    public static func mediaAddingPhotos(_ n: Int) -> String {
        n == 1 ? "Adding the photo to search…" : "Adding \(n) photos to search…"
    }

    public static func mediaAdding(_ n: Int) -> String {
        n == 1 ? "Reading the recording on this Mac so you can search what it says…"
            : "Reading \(n) recordings on this Mac so you can search what they say…"
    }


    public static let mediaSpeechDenied =
        "Kept without its words: speech recognition is off for Cicada (System Settings → Privacy & Security → Speech Recognition)."
    public static let mediaNoSpeechModel =
        "Kept without its words: this Mac has no speech model for your language yet (turn on Dictation in System Settings → Keyboard)."
    public static let mediaNoWords = "Kept without its words: no speech could be read from it on this Mac."

    // MARK: Files in the app (2026-10-29)
    /// File menu — macOS's own title case for a menu item; the twin of dropping a recording on the window.
    public static let mediaFileMenuItem = "Add Recording, Video or Photo…"
    public static let mediaPickerMessage = "Choose recordings, videos or photos to add to search. They're read on this Mac."
    /// A frame row's detail line in the find palette.
    public static let findFrameDetail = "a frame of a video you added"
    public static let findPhotoDetail = "a photo you added"
    public static let findSavedPictureDetail = "a picture you saved"
    // MARK: The viewer (ROR-117) — DR-59: a sentence at most, plain verbs.
    public static let mediaFilesTitle = "Added files"
    public static let mediaListEmpty = "Nothing added yet."
    public static let mediaAdd = "Add…"
    public static let mediaFilesMenuItem = "Added Files…"
    public static let mediaGone = "That file isn't on this Mac."
    public static let mediaChooseIt = "Choose it…"
    public static let mediaNotTheFile = "That isn't the same file."
    public static let mediaOpenDefault = "Open in default app"
    public static let mediaShowInFinder = "Show in Finder"
    public static let mediaBack = "Back to added files"
    public static let mediaClose = "Close"
    public static let mediaPlay = "Play"
    public static let mediaPause = "Pause"
    public static let mediaPosition = "Position"
    public static let mediaZoomIn = "Zoom in"
    public static let mediaZoomOut = "Zoom out"
    public static let mediaOpenPage = "Open page"
    // ROR-131 — the players' controls.
    public static let mediaSkipBack = "Back 10 seconds"
    public static let mediaSkipForward = "Forward 10 seconds"
    public static let mediaSpeed = "Speed"
    public static let mediaMute = "Mute"
    public static let mediaUnmute = "Unmute"
    public static let mediaFit = "Fit to window"
    public static func mediaZoomLevel(_ percent: String) -> String { "Photo, zoom \(percent)" }
    // MARK: A recording's page (ROR-117) — the player, the facts, then the words.
    public static let mediaWordsTitle = "The recording's words"
    public static func mediaTranscribedBy(_ name: String) -> String { "Transcribed by \(name)" }
    /// ROR-117 / ruling 68: the one quiet action on a page with words and no summary yet.
    public static let mediaReadNow = "Read it now"
    public static let mediaReading = "Reading…"
    public static let mediaReadFailed = "Couldn't read it just now. Try again in a moment."
    public static let mediaKindRecording = "Recording"
    public static let mediaKindVideo = "Video"
    public static let mediaKindPhoto = "Photo"
    public static let mediaFileMoved = "Cicada doesn't know where that file is now. Add it again to open it from here."
}
