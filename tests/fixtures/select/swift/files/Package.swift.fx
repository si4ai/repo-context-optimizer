// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "Fx",
    targets: [
        .target(name: "Fx"),
        .target(name: "Report", dependencies: ["Fx"]),
        .testTarget(name: "FxTests", dependencies: ["Fx"]),
        .testTarget(name: "ReportTests", dependencies: ["Report"]),
    ]
)
