import Foundation
import SwiftData

@main
struct LedgerChecks {
    @MainActor
    static func main() throws {
        for (input, expected) in [("0,01", 1), ("12.5", 1250), (" 12,50 ", 1250), ("3", 300)] {
            precondition(Euro.cents(input) == Int64(expected))
        }
        for invalid in ["", "0", "-1", "1.000,00", "1,234", "1,", "1x", "10000000000"] {
            precondition(Euro.cents(invalid) == nil)
        }
        precondition(Euro.input(12345) == "123,45")
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let schema = Schema([Booking.self, Receipt.self])
        let configuration = ModelConfiguration(schema: schema, url: folder.appendingPathComponent("ledger.store"))
        func open() throws -> ModelContainer {
            try ModelContainer(for: schema, configurations: [configuration])
        }

        let bytes = Data("Testbeleg".utf8)
        let id: UUID
        do {
            let store = try open()
            let context = store.mainContext
            let entry = Booking(flow: .expense, cents: 1250, note: "Markt", date: Date())
            let income = Booking(flow: .income, cents: 2000, note: "Verkauf", date: Date())
            precondition(entry.uuid != income.uuid)
            id = entry.uuid
            context.insert(entry)
            context.insert(income)
            let receipt = Receipt(name: "Beleg.pdf", fileExtension: "pdf", contents: bytes)
            context.insert(receipt)
            entry.receipts = [receipt]
            try context.save()
        }
        do {
            let store = try open()
            let context = store.mainContext
            let entries = try context.fetch(FetchDescriptor<Booking>())
            let entry = entries.first { $0.uuid == id }!
            precondition(entries.count == 2 && entry.flow == .expense && entry.cents == 1250)
            precondition(entry.receipts.first?.contents == bytes)
            entry.note = "Wochenmarkt"
            entry.cents = 1199
            try context.save()
        }
        do {
            let store = try open()
            let context = store.mainContext
            let entries = try context.fetch(FetchDescriptor<Booking>())
            let entry = entries.first { $0.uuid == id }!
            precondition(entry.note == "Wochenmarkt" && entry.cents == 1199)
            context.delete(entry)
            try context.save()
            let receiptCount = try context.fetchCount(FetchDescriptor<Receipt>())
            let remaining = try context.fetch(FetchDescriptor<Booking>())
            precondition(receiptCount == 0 && remaining.count == 1 && remaining[0].flow == .income)
        }
        print("Beträge, IDs, Persistenz und Beleg-Lebenszyklus geprüft.")
    }
}
