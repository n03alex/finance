import Foundation
import ImageIO
import PDFKit
import PhotosUI
import SwiftUI
import UniformTypeIdentifiers

struct ImportedReceipt {
    let name: String
    let suffix: String
    let data: Data

    enum ImportError: LocalizedError {
        case size, format, unreadable
        var errorDescription: String? {
            switch self {
            case .size: return "Bitte wähle einen Beleg mit höchstens 20 MB."
            case .format: return "Der Beleg muss ein lesbares Bild oder PDF sein."
            case .unreadable: return "Der ausgewählte Beleg konnte nicht gelesen werden."
            }
        }
    }

    private static let limit = 20_000_000

    private init(data: Data, filename: String?) throws {
        guard data.count <= Self.limit else { throw ImportError.size }
        let ext: String
        if let source = CGImageSourceCreateWithData(data as CFData, nil),
           CGImageSourceGetCount(source) > 0,
           let type = CGImageSourceGetType(source),
           let suffix = UTType(type as String)?.preferredFilenameExtension {
            ext = suffix
        } else if let pdf = PDFDocument(data: data), pdf.pageCount > 0 {
            ext = "pdf"
        } else {
            throw ImportError.format
        }
        self.data = data
        suffix = ext
        name = filename ?? "Foto.\(ext)"
    }

    static func photo(_ item: PhotosPickerItem) async throws -> Self {
        guard let data = try await item.loadTransferable(type: Data.self) else {
            throw ImportError.unreadable
        }
        return try Self(data: data, filename: nil)
    }

    static func file(_ url: URL) async throws -> Self {
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        if let size = try url.resourceValues(forKeys: [.fileSizeKey]).fileSize, size > limit {
            throw ImportError.size
        }
        return try Self(data: Data(contentsOf: url, options: .mappedIfSafe), filename: url.lastPathComponent)
    }
}
