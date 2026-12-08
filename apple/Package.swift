// swift-tools-version: 6.0
// The native engine. It builds on Linux (logic, HTTP, tests) and on macOS (the app links it).
// Apple speech, translation and microphone code lives in the app target, behind the protocols here.
import PackageDescription

let package = Package(
    name: "PentecostEngine",
    products: [
        .library(name: "PentecostEngine", targets: ["PentecostEngine"]),
    ],
    targets: [
        .target(
            name: "PentecostEngine",
            resources: [
                .copy("Glossary"),
            ],
            swiftSettings: [
                .swiftLanguageMode(.v5),
            ]
        ),
        .testTarget(
            name: "PentecostEngineTests",
            dependencies: ["PentecostEngine"],
            swiftSettings: [
                .swiftLanguageMode(.v5),
            ]
        ),
    ]
)
