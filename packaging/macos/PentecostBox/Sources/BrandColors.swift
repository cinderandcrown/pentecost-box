import AppKit
import SwiftUI

/// Brand colors for Pentecost Box, sampled from the Fire from Heaven icon art
/// (packaging/macos/branding/source/fire-from-heaven-1024.jpg).
///
/// Named colors with the same values also live in Assets.xcassets (Charcoal, Gold,
/// FlameOrange, WhiteHot). These constants are the ones the Swift code uses, so the
/// tints still work if the catalog is missing during a scratch build.
enum PBoxColor {
    /// Most common background of the art. The brief's target was #1F1F1F; the art itself is #242424.
    static let charcoal = Color(.sRGB, red: 36 / 255, green: 36 / 255, blue: 36 / 255, opacity: 1)
    /// Mid-flame gold, sampled at the body of the main flame (#F7B82D). The brief's target was #F5B53B.
    static let gold = Color(.sRGB, red: 247 / 255, green: 184 / 255, blue: 45 / 255, opacity: 1)
    /// Falling-tongue / outer-flame orange (#E68A33). The brief's target was #E8892B.
    static let flameOrange = Color(.sRGB, red: 230 / 255, green: 138 / 255, blue: 51 / 255, opacity: 1)
    /// Heavenly light burst at the top of the art (#FFFBD6). The brief's target was #FFF4D6.
    static let whiteHot = Color(.sRGB, red: 255 / 255, green: 251 / 255, blue: 214 / 255, opacity: 1)

    enum ns {
        static let charcoal = NSColor(srgbRed: 36 / 255, green: 36 / 255, blue: 36 / 255, alpha: 1)
        static let gold = NSColor(srgbRed: 247 / 255, green: 184 / 255, blue: 45 / 255, alpha: 1)
        static let flameOrange = NSColor(srgbRed: 230 / 255, green: 138 / 255, blue: 51 / 255, alpha: 1)
        static let whiteHot = NSColor(srgbRed: 255 / 255, green: 251 / 255, blue: 214 / 255, alpha: 1)
    }
}
