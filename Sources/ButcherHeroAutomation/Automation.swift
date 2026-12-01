import AppKit
import ApplicationServices
import Darwin
import Foundation
import ImageIO
import UniformTypeIdentifiers
import RewardAutomationCore

private struct AutomationError: LocalizedError {
    let errorDescription:String?
    init(_ message:String){errorDescription=message}
}

private struct JournalEvent:Codable {
    let schemaVersion:Int
    let event:String, timestamp:String, runID:String
    let claimID:String?
    let reward:FreeReward?
    let evidence:String?
    let message:String?
}

private final class Journal {
    let root:URL,runID=UUID().uuidString
    let encoder=JSONEncoder()
    let handle:FileHandle
    init(root:URL)throws {
        self.root=root
        try FileManager.default.createDirectory(at:root.appendingPathComponent("evidence"),withIntermediateDirectories:true)
        let path=root.appendingPathComponent("events.jsonl")
        let fd=open(path.path,O_CREAT|O_WRONLY|O_APPEND,mode_t(0o600))
        guard fd>=0 else{throw AutomationError("Jutalomnapló nem nyitható meg.")}
        handle=FileHandle(fileDescriptor:fd,closeOnDealloc:true)
        encoder.outputFormatting=[.sortedKeys,.withoutEscapingSlashes]
    }
    deinit{try? handle.close()}
    static func stamp(_ date:Date=Date())->String {
        let f=ISO8601DateFormatter();f.formatOptions=[.withInternetDateTime,.withFractionalSeconds];return f.string(from:date)
    }
    func append(_ event:String,claimID:String?=nil,reward:FreeReward?=nil,evidence:String?=nil,message:String?=nil,at:Date=Date())throws {
        let e=JournalEvent(schemaVersion:1,event:event,timestamp:Self.stamp(at),runID:runID,claimID:claimID,reward:reward,evidence:evidence,message:message)
        var data=try encoder.encode(e);data.append(10)
        guard flock(handle.fileDescriptor,LOCK_EX)==0 else{throw AutomationError("Jutalomnapló nem zárolható.")}
        defer{flock(handle.fileDescriptor,LOCK_UN)}
        try handle.write(contentsOf:data);try handle.synchronize()
    }
}

@main struct Automation {
    @MainActor static func main()async {
        _ = NSApplication.shared
        NSApplication.shared.setActivationPolicy(.prohibited)
        do {try await run(Array(CommandLine.arguments.dropFirst()))}
        catch {fputs("HIBA: \(error.localizedDescription)\n",stderr);exit(1)}
    }
    @MainActor static func run(_ args:[String])async throws {
        guard let command=args.first else{print(usage);return}
        if command=="badge-signature" {
            guard args.count==2,let source=CGImageSourceCreateWithURL(URL(fileURLWithPath:args[1]) as CFURL,nil),
                  let image=CGImageSourceCreateImageAtIndex(source,0,nil),let signature=try FreeBadgeMatcher.calibrationSignature(image)
            else{throw AutomationError("badge-signature <visually-reviewed-FREE.png>")}
            print(String(decoding:try JSONEncoder().encode(signature),as:UTF8.self));return
        }
        if command=="inspect" {
            guard args.count==2,let source=CGImageSourceCreateWithURL(URL(fileURLWithPath:args[1]) as CFURL,nil),let image=CGImageSourceCreateImageAtIndex(source,0,nil) else{throw AutomationError("inspect <frame.png>")}
            let encoder=JSONEncoder();encoder.outputFormatting=[.prettyPrinted,.sortedKeys]
            print(String(decoding:try encoder.encode(RewardVision().observe(image)),as:UTF8.self));return
        }
        if command=="inspect-crystal" || command=="inspect-event" {
            guard args.count==2,let source=CGImageSourceCreateWithURL(URL(fileURLWithPath:args[1]) as CFURL,nil),
                  let image=CGImageSourceCreateImageAtIndex(source,0,nil) else{throw AutomationError("inspect-crystal <frame.png>")}
            let hud=try RewardVision().observe(image).gameHUDVisible
            if command=="inspect-event" {
                print(String(decoding:try JSONEncoder().encode(EventEndVision().observe(image,hudVisible:hud)),as:UTF8.self))
            } else {
                print(String(decoding:try JSONEncoder().encode(CrystalVision().observe(image,hudVisible:hud)),as:UTF8.self))
            };return
        }
        let root=appData.appendingPathComponent("free-rewards",isDirectory:true)
        if command=="stats" {try stats(root:root,args:Array(args.dropFirst()));return}
        if command=="reconcile" {try reconcile(root:root,args:Array(args.dropFirst()));return}
        if command=="crystal-results" {
            // Offline: logs opened crystals from saved result frames; no capture, no input.
            var rest=Array(args.dropFirst())[...],folder:URL?,out:URL?,source="cli"
            func path(_ text:String)->URL {URL(fileURLWithPath:(text as NSString).expandingTildeInPath)}
            while let arg=rest.popFirst() {
                switch arg {
                case "--root":guard let v=rest.popFirst() else{throw AutomationError(usage)};folder=path(v)
                case "--out":guard let v=rest.popFirst() else{throw AutomationError(usage)};out=path(v)
                case "--source":guard let v=rest.popFirst() else{throw AutomationError(usage)};source=v
                default:throw AutomationError(usage)
                }
            }
            let crystalRoot=folder ?? appData.appendingPathComponent("crystal-rewards",isDirectory:true)
            let added=try CrystalResultLog.update(root:crystalRoot,results:out ?? crystalRoot.appendingPathComponent("results.jsonl"),source:source)
            for e in added {
                let r=e.result
                print("\(e.openedAt) \(e.claimID.prefix(8)) \(r.rarity ?? "?")/\(r.gem ?? "?") L\(r.level.map(String.init) ?? "?") \(r.stat ?? "?") \(r.rawAmount ?? "?")\(e.evidenceMissing == true ? " (frame missing)":"")")
            }
            print("Logged \(added.count) crystals.");return
        }
        throw AutomationError(usage)
    }
    static func stats(root:URL,args:[String])throws {
        var from=Date.distantPast,to=Date.distantFuture,i=0
        var path=root.appendingPathComponent("events.jsonl")
        func date(_ s:String)->Date? {let f=ISO8601DateFormatter();f.formatOptions=[.withInternetDateTime,.withFractionalSeconds];return f.date(from:s) ?? ISO8601DateFormatter().date(from:s)}
        while i<args.count {
            if args[i]=="--log" {
                guard i+1<args.count else{throw AutomationError("--log fájl hiányzik")}
                path=URL(fileURLWithPath:args[i+1]);i+=2;continue
            }
            guard i+1<args.count,let value=date(args[i+1]) else{throw AutomationError("stats --from/--to ISO8601 dátum időzónával")}
            if args[i]=="--from" {from=value}else if args[i]=="--to" {to=value}else{throw AutomationError("Ismeretlen statisztikakapcsoló")};i+=2
        }
        guard from<=to else{throw AutomationError("A kezdőidő későbbi a végidőnél.")}
        guard FileManager.default.fileExists(atPath:path.path) else{print("Még nincs jutalomnapló.");return}
        var allClicks:[String:JournalEvent]=[:],corrected:[String:FreeReward]=[:],confirmed=Set<String>(),malformed=0,attempts=0
        for line in try String(contentsOf:path,encoding:.utf8).split(separator:"\n") {
            guard let e=try? JSONDecoder().decode(JournalEvent.self,from:Data(line.utf8)) else{malformed+=1;continue}
            guard let id=e.claimID else{continue}
            if e.event=="click_sent" {
                allClicks[id]=e
                if let d=date(e.timestamp),d>=from,d<to {attempts+=1}
            }
            if e.event=="claim_confirmed_ui"{confirmed.insert(id)}
            if e.event=="reward_corrected",let reward=e.reward{corrected[id]=reward}
        }
        // Attribute a retried claim to its final sent attempt. A failed earlier
        // attempt in a different interval must not also acquire the later gain.
        let clicks=allClicks.filter {_,event in
            guard let d=date(event.timestamp) else{return false};return d>=from && d<to
        }
        var totals=Dictionary(uniqueKeysWithValues:RewardIconClassifier.kinds.map{($0,Decimal.zero)}),unknown=0
        for (id,event) in clicks where confirmed.contains(id) {
            guard let reward=corrected[id] ?? event.reward,RewardIconClassifier.kinds.contains(reward.kind),let text=reward.amount,let n=Decimal(string:text,locale:Locale(identifier:"en_US_POSIX")) else{unknown+=1;continue}
            totals[reward.kind,default:0]+=n
        }
        let result:[String:Any]=["clicks":clicks.count,"click_attempts":attempts,"confirmed_ui_claims":clicks.keys.filter{confirmed.contains($0)}.count,
            "unconfirmed_or_pending":clicks.keys.filter{!confirmed.contains($0)}.count,
            "unknown_confirmed_rewards":unknown,"malformed_lines":malformed,
            "totals":totals.mapValues{NSDecimalNumber(decimal:$0).stringValue},
            "note":"One reward per UI-confirmed claim, attributed to its final click attempt; attempts are counted separately. No independent account-stat verification."]
        print(String(decoding:try JSONSerialization.data(withJSONObject:result,options:[.prettyPrinted,.sortedKeys]),as:UTF8.self))
    }
    /// Re-reads saved evidence of claims whose kind or amount is still unknown ("?" in the app)
    /// with the current recogniser and appends reward_corrected lines; nothing is rewritten.
    /// A correction needs every saved pre-click frame of the claim to agree on one known kind
    /// and amount, and a known original kind must not change.
    static func reconcile(root defaultRoot:URL,args:[String]=[])throws {
        let usage="reconcile [--current-run] [--dry-run] [--root <journal folder>]"
        var root=defaultRoot,currentRun=false,dryRun=false,rest=args[...]
        while let arg=rest.popFirst() {
            switch arg {
            case "--current-run":currentRun=true
            case "--dry-run":dryRun=true
            case "--root":
                guard let path=rest.popFirst() else{throw AutomationError(usage)}
                root=URL(fileURLWithPath:(path as NSString).expandingTildeInPath,isDirectory:true)
            default:throw AutomationError(usage)
            }
        }
        let path=root.appendingPathComponent("events.jsonl")
        let events=try String(contentsOf:path,encoding:.utf8).split(separator:"\n").compactMap{try? JSONDecoder().decode(JournalEvent.self,from:Data($0.utf8))}
        func complete(_ reward:FreeReward?)->Bool {reward.map{$0.kind != "unknown" && $0.amount != nil} ?? false}
        var corrected:[String:FreeReward]=[:]
        for event in events where event.event=="reward_corrected" {
            if let id=event.claimID,let reward=event.reward {corrected[id]=reward}
        }
        let formatter=ISO8601DateFormatter();formatter.formatOptions=[.withInternetDateTime,.withFractionalSeconds]
        func date(_ text:String)->Date? {formatter.date(from:text) ?? ISO8601DateFormatter().date(from:text)}
        var since:Date?
        if currentRun {
            guard let start=events.last(where:{$0.event=="watcher_started"}),let parsed=date(start.timestamp) else{throw AutomationError("Nincs azonosítható aktuális gyűjtési futás.")}
            since=parsed
        }
        var latest:[String:JournalEvent]=[:],frames:[String:[String]]=[:]
        for event in events {
            guard let id=event.claimID else{continue}
            if event.event=="click_sent" {latest[id]=event}
            // Pre-click frames only: the after-frame no longer shows the card.
            if ["click_intent","click_validated","click_sent"].contains(event.event),let evidence=event.evidence,
               !(frames[id] ?? []).contains(evidence) {frames[id,default:[]].append(evidence)}
        }
        let journal:Journal?=dryRun ? nil:try Journal(root:root),vision=RewardVision()
        var count=0,skipped=0
        for event in latest.values.sorted(by:{$0.timestamp<$1.timestamp}) {
            if let since {guard let at=date(event.timestamp),at>=since else{continue}}
            guard let id=event.claimID,let old=corrected[id] ?? event.reward,!complete(old) else{continue}
            var readings:[FreeReward?]=[]
            for evidence in frames[id] ?? [] {
                guard let source=CGImageSourceCreateWithURL(root.appendingPathComponent(evidence) as CFURL,nil),
                      let image=CGImageSourceCreateImageAtIndex(source,0,nil) else{continue}
                readings.append(try vision.observe(image).reward)
            }
            let described=readings.map{"\($0?.kind ?? "-")/\($0?.amount ?? "?")"}.joined(separator:", ")
            guard let reward=readings.first ?? nil,complete(reward),
                  readings.allSatisfy({$0?.kind==reward.kind && $0?.amount==reward.amount}),
                  old.kind=="unknown" || old.kind==reward.kind else {
                skipped+=1
                print("\(event.timestamp) \(id): \(old.kind)/\(old.amount ?? "?") not corrected (\(readings.count) frames: \(described))")
                continue
            }
            try journal?.append("reward_corrected",claimID:id,reward:reward,evidence:event.evidence,
                message:"Offline reinspection of all \(readings.count) saved pre-click frames with the current recogniser; original event and confirmation status preserved")
            print("\(event.timestamp) \(id): \(old.kind)→\(reward.kind), ?→\(reward.amount ?? "?") (\(readings.count) agreeing frames)")
            count+=1
        }
        print(dryRun ? "Dry run, nothing written. Correctable: \(count), not correctable: \(skipped).":"Corrected from evidence: \(count), not correctable: \(skipped). Original lines preserved.")
    }
    /// The Butcher Hero Autoplayer app's journals (the app is the only collector since 375).
    static let appData=FileManager.default.urls(for:.applicationSupportDirectory,in:.userDomainMask)[0]
        .appendingPathComponent("Butcher Hero",isDirectory:true)
    static let usage="""
    Offline tools for the Butcher Hero Autoplayer app's journals (no capture, no input).
    Default journal folder: ~/Library/Application Support/Butcher Hero/{free-rewards,crystal-rewards}
    ButcherHeroAutomation inspect <frame.png>
    ButcherHeroAutomation inspect-crystal <frame.png>
    ButcherHeroAutomation inspect-event <frame.png>
    ButcherHeroAutomation badge-signature <visually-reviewed-FREE.png>
    ButcherHeroAutomation stats [--from 2026-10-29T22:00:00+02:00] [--to 2026-10-30T08:00:00+02:00] [--log <events.jsonl>]
    ButcherHeroAutomation reconcile [--current-run] [--dry-run] [--root <journal folder>]  # re-read "?" rewards from evidence; appends reward_corrected
    ButcherHeroAutomation crystal-results [--root <crystal journal folder>] [--out <results.jsonl>] [--source cli|app]  # log opened crystals from saved result frames
    """
}
