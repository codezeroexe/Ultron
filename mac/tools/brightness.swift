// Built-in display brightness via DisplayServices (the `brightness` Homebrew tool can't read it on this Mac).
// Usage: ultron-brightness          prints the level, 0.0 to 1.0
//        ultron-brightness 0.5      sets it
import CoreGraphics
import Foundation

let lib = dlopen("/System/Library/PrivateFrameworks/DisplayServices.framework/DisplayServices", RTLD_NOW)
typealias Get = @convention(c) (UInt32, UnsafeMutablePointer<Float>) -> Int32
typealias Set = @convention(c) (UInt32, Float) -> Int32
guard let lib, let g = dlsym(lib, "DisplayServicesGetBrightness"), let s = dlsym(lib, "DisplayServicesSetBrightness") else {
    FileHandle.standardError.write("DisplayServices not available\n".data(using: .utf8)!); exit(1)
}
let display = CGMainDisplayID()
if CommandLine.arguments.count > 1, let v = Float(CommandLine.arguments[1]) {
    exit(unsafeBitCast(s, to: Set.self)(display, max(0, min(1, v))) == 0 ? 0 : 1)
}
var level: Float = -1
guard unsafeBitCast(g, to: Get.self)(display, &level) == 0 else { exit(1) }
print(String(format: "%.3f", level))
