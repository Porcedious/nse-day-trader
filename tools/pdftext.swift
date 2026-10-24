// pdftext: PDF -> text with macOS's own frameworks (no Homebrew, no pip). Used by the IPO tool for RHPs.
//   PDFKit reads pages that carry text (most RHPs); Vision OCR reads pages that are only images (scanned
//   newspaper price-band ads, the RATIOS files).
//
//   swift tools/pdftext.swift FILE.pdf                  # every page, "=== page N of M (text|ocr|empty) ===" before each
//   swift tools/pdftext.swift FILE.pdf 10 25            # pages 10 to 25 (1-based)
//   swift tools/pdftext.swift FILE.pdf --ocr            # OCR every page, even ones with a text layer
//   swift tools/pdftext.swift FILE.pdf --no-ocr         # never OCR (fast; image pages come out empty)
//   swiftc -O -o data/cache/bin/pdftext tools/pdftext.swift   # compile once (minutes the first time): fast start-up
//
// A page with fewer than 40 characters of text counts as an image page and is OCRed (English, accurate mode,
// rendered at 2x). OCR can misread digits: numbers from an OCR page are marked "ocr" so the IPO tool can say so.
// Exit codes: 0 text written; 1 bad arguments; 2 not a readable PDF; 3 a locked (encrypted) PDF.
import Foundation
import PDFKit
import Vision

var args = Array(CommandLine.arguments.dropFirst())
let forceOCR = args.contains("--ocr")
let noOCR = args.contains("--no-ocr")
args.removeAll { $0 == "--ocr" || $0 == "--no-ocr" }
if args.isEmpty {
    FileHandle.standardError.write("usage: pdftext FILE.pdf [FIRST_PAGE [LAST_PAGE]] [--ocr|--no-ocr]\n".data(using: .utf8)!)
    exit(1)
}
guard let doc = PDFDocument(url: URL(fileURLWithPath: args[0])) else {
    FileHandle.standardError.write("pdftext: not a readable PDF: \(args[0])\n".data(using: .utf8)!)
    exit(2)
}
if doc.isLocked {
    FileHandle.standardError.write("pdftext: the PDF is locked (encrypted)\n".data(using: .utf8)!)
    exit(3)
}

func ocr(_ page: PDFPage) -> String {
    let box = page.bounds(for: .mediaBox)
    let scale: CGFloat = 2.0
    let w = Int(box.width * scale), h = Int(box.height * scale)
    guard w > 0, h > 0, let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                                            space: CGColorSpaceCreateDeviceRGB(),
                                            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return "" }
    ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
    ctx.scaleBy(x: scale, y: scale)
    page.draw(with: .mediaBox, to: ctx)
    guard let image = ctx.makeImage() else { return "" }
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false        // keep numbers as printed
    request.recognitionLanguages = ["en-US"]
    try? VNImageRequestHandler(cgImage: image, options: [:]).perform([request])
    let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }
    return lines.joined(separator: "\n")
}

let first = max(1, args.count > 1 ? Int(args[1]) ?? 1 : 1)
let last = min(doc.pageCount, args.count > 2 ? Int(args[2]) ?? doc.pageCount : doc.pageCount)
var out = ""
if first <= last {
    for i in first...last {
        guard let page = doc.page(at: i - 1) else { continue }
        var text = page.string ?? ""
        var how = "text"
        if !noOCR && (forceOCR || text.trimmingCharacters(in: .whitespacesAndNewlines).count < 40) {
            text = ocr(page)
            how = "ocr"
        }
        if text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { how = "empty" }
        out += "=== page \(i) of \(doc.pageCount) (\(how)) ===\n" + text + "\n"
    }
}
FileHandle.standardOutput.write(out.data(using: .utf8)!)
