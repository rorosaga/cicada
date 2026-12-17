// swift-tools-version: 5.10
import PackageDescription

// Link against the SDK we build with, not the deployment floor. SwiftPM's default build system (swiftbuild, Swift 6.3+)
// hands the linking clang `--sysroot` only, so it cannot read the SDK's version and stamps LC_BUILD_VERSION with the
// floor: `sdk 14.0`. macOS then runs the app in its macOS 14 compatibility mode and draws the old controls, ignoring
// newer ones such as `buttonBorderShape(.capsule)`. `-isysroot` lets clang read the SDK's version. The path is the
// `SDKROOT` that `/usr/bin/swift` (xcrun) sets for the toolchain; `bundle.sh` checks the stamp after every build.
// The floor stays `.macOS(.v14)`: newer APIs go behind `if #available`.
let currentSDK: [LinkerSetting] = Context.environment["SDKROOT"].map {
    [.unsafeFlags(["-Xclang-linker", "-isysroot", "-Xclang-linker", $0])]
} ?? []

let package = Package(
    name: "CicadaApp",
    platforms: [.macOS(.v14)],
    targets: [
        .target(
            name: "CicadaUI",
            swiftSettings: [.unsafeFlags(["-Xfrontend", "-warn-long-expression-type-checking=150"])]
        ),
        .executableTarget(
            name: "CicadaApp",
            dependencies: ["CicadaUI"],
            resources: [.copy("Resources")],
            // A warning, never an error: an expression slow to type-check here fails on the slower release runner
            // ("unable to type-check this expression in reasonable time", 0.6.0) — split it before it ships.
            swiftSettings: [.unsafeFlags(["-Xfrontend", "-warn-long-expression-type-checking=150"])],
            linkerSettings: currentSDK
        ),
        .testTarget(
            name: "CicadaUITests",
            dependencies: ["CicadaUI"],
            linkerSettings: currentSDK
        ),
        .testTarget(
            name: "CicadaAppTests",
            dependencies: ["CicadaApp"],
            resources: [.copy("Fixtures/sprites")],
            linkerSettings: currentSDK
        )
    ]
)
