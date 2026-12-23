import Foundation
import SwiftData

enum Flow: String, CaseIterable, Identifiable {
    case expense, income
    var id: Self { self }
    var title: String { self == .income ? "Einnahme" : "Ausgabe" }
    var symbol: String { self == .income ? "arrow.down.left" : "arrow.up.right" }
}

enum Euro {
    static let locale = Locale(identifier: "de_DE")

    // Allow a comma or a point as decimal separator. Grouping is intentionally unsupported.
    static func cents(_ input: String) -> Int64? {
        let value = input.trimmingCharacters(in: .whitespacesAndNewlines)
            .replacingOccurrences(of: ",", with: ".")
        let pieces = value.split(separator: ".", omittingEmptySubsequences: false)
        guard (1...2).contains(pieces.count), (1...10).contains(pieces[0].count),
              pieces.allSatisfy({ !$0.isEmpty && $0.utf8.allSatisfy { (48...57).contains($0) } }),
              let whole = Int64(pieces[0]) else { return nil }
        var fraction: Int64 = 0
        if pieces.count == 2 {
            guard pieces[1].count <= 2, let digits = Int64(pieces[1]) else { return nil }
            fraction = pieces[1].count == 1 ? digits * 10 : digits
        }
        let result = whole * 100 + fraction
        return result > 0 ? result : nil
    }

    static func input(_ cents: Int64) -> String {
        String(format: "%lld,%02lld", cents / 100, cents % 100)
    }

    static func display(_ cents: Decimal) -> String {
        (cents / 100).formatted(.currency(code: "EUR").locale(locale))
    }
}

@Model
final class Booking {
    @Attribute(.unique) var uuid: UUID
    var kind: String
    var cents: Int64
    var note: String
    var date: Date
    @Relationship(deleteRule: .cascade) var receipts: [Receipt]

    init(flow: Flow, cents: Int64, note: String, date: Date) {
        uuid = UUID()
        kind = flow.rawValue
        self.cents = cents
        self.note = note
        self.date = date
        receipts = []
    }

    var flow: Flow { Flow(rawValue: kind) ?? .expense }
    var signedAmount: String {
        (flow == .income ? "+" : "−") + Euro.display(Decimal(cents))
    }
}

@Model
final class Receipt {
    @Attribute(.unique) var uuid: UUID
    var name: String
    var fileExtension: String
    @Attribute(.externalStorage) var contents: Data

    init(name: String, fileExtension: String, contents: Data) {
        uuid = UUID()
        self.name = name
        self.fileExtension = fileExtension
        self.contents = contents
    }
}
