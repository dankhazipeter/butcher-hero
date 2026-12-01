import AppKit
import SwiftUI

// MARK: - Read-only save browser (375)
//
// Shows the game's own save (game_data.bin, MessagePack) as an expandable tree and, for a
// selected number, the exact Terminal command that changes it with scripts/butcher-save-edit.py.
// The app never writes the save: editing stays in the reviewed Python tool (hash, backup,
// PlayerPrefs alignment, encoding changes). Reading happens off the main thread and has no
// connection to the collector.

/// Minimal MessagePack reader for the save file. Throws on anything malformed.
enum MsgPack {
    indirect enum Value {
        case map([(key:Value,value:Value)]),array([Value])
        case str(String),int(Int64),uint(UInt64),double(Double),float(Float)
        case bool(Bool),null,bin(Int),ext(Int8,Int)
    }
    struct Malformed:LocalizedError {
        let at:Int
        var errorDescription:String? {L("Hibás MessagePack a(z) \(at). bájtnál.","Malformed MessagePack at byte \(at).")}
    }

    struct Reader {
        let bytes:[UInt8]
        var pos=0
        init(_ data:Data) {bytes=[UInt8](data)}

        private mutating func take(_ n:Int)throws->ArraySlice<UInt8> {
            guard n>=0,pos+n<=bytes.count else{throw Malformed(at:pos)}
            defer{pos+=n}
            return bytes[pos..<pos+n]
        }
        private mutating func uint(_ n:Int)throws->UInt64 {
            try take(n).reduce(UInt64(0)){($0<<8)|UInt64($1)}
        }
        private mutating func string(_ n:Int)throws->String {
            String(decoding:try take(n),as:UTF8.self)
        }
        private mutating func items(_ n:Int)throws->[Value] {
            var out:[Value]=[];out.reserveCapacity(min(n,4096))
            for _ in 0..<n {out.append(try read())}
            return out
        }
        private mutating func pairs(_ n:Int)throws->[(key:Value,value:Value)] {
            var out:[(key:Value,value:Value)]=[];out.reserveCapacity(min(n,4096))
            for _ in 0..<n {let k=try read();out.append((k,try read()))}
            return out
        }

        mutating func read()throws->Value {
            let code=try uint(1)
            switch code {
            case 0x00...0x7F:return .int(Int64(code))
            case 0xE0...0xFF:return .int(Int64(code)-0x100)
            case 0x80...0x8F:return .map(try pairs(Int(code & 0x0F)))
            case 0x90...0x9F:return .array(try items(Int(code & 0x0F)))
            case 0xA0...0xBF:return .str(try string(Int(code & 0x1F)))
            case 0xC0:return .null
            case 0xC2:return .bool(false)
            case 0xC3:return .bool(true)
            case 0xC4,0xC5,0xC6:
                let n=Int(try uint(code==0xC4 ? 1:code==0xC5 ? 2:4));_=try take(n);return .bin(n)
            case 0xC7,0xC8,0xC9:
                let n=Int(try uint(code==0xC7 ? 1:code==0xC8 ? 2:4))
                let type=Int8(bitPattern:UInt8(try uint(1)));_=try take(n);return .ext(type,n)
            case 0xCA:return .float(Float(bitPattern:UInt32(try uint(4))))
            case 0xCB:return .double(Double(bitPattern:try uint(8)))
            case 0xCC:return .uint(try uint(1))
            case 0xCD:return .uint(try uint(2))
            case 0xCE:return .uint(try uint(4))
            case 0xCF:return .uint(try uint(8))
            case 0xD0:return .int(Int64(Int8(truncatingIfNeeded:try uint(1))))
            case 0xD1:return .int(Int64(Int16(truncatingIfNeeded:try uint(2))))
            case 0xD2:return .int(Int64(Int32(truncatingIfNeeded:try uint(4))))
            case 0xD3:return .int(Int64(bitPattern:try uint(8)))
            case 0xD4...0xD8:
                let n=[0xD4:1,0xD5:2,0xD6:4,0xD7:8,0xD8:16][Int(code)]!
                let type=Int8(bitPattern:UInt8(try uint(1)));_=try take(n);return .ext(type,n)
            case 0xD9,0xDA,0xDB:return .str(try string(Int(try uint(code==0xD9 ? 1:code==0xDA ? 2:4))))
            case 0xDC,0xDD:return .array(try items(Int(try uint(code==0xDC ? 2:4))))
            case 0xDE,0xDF:return .map(try pairs(Int(try uint(code==0xDE ? 2:4))))
            default:throw Malformed(at:pos-1)
            }
        }
    }
}

/// One line of the tree. `path` is exactly what `butcher-save-edit.py --set-field` and
/// `--tree` accept (item arrays by their unique `key`, other arrays by index).
struct SaveNode:Identifiable {
    enum Kind {case map,array,number(isInteger:Bool),text,bool,null,other}
    let id:String
    let path:String
    let label:String
    let itemName:String?
    let kind:Kind
    let value:String
    let children:[SaveNode]
    var isContainer:Bool {if case .map=kind {return true};if case .array=kind {return true};return false}
    var isNumber:Bool {if case .number=kind {return true};return false}
}

enum SaveTree {
    /// The game's sandbox container; reading it may need the app's Full Disk Access.
    static let file=FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Containers/com.multicastgames.butcher/Data/Documents/game_data.bin")

    struct Loaded {
        let sections:[SaveNode]
        let modified:Date?
        let count:Int
    }

    static func load()throws->Loaded {
        let data=try Data(contentsOf:file)
        var reader=MsgPack.Reader(data)
        guard case .map(let root)=try reader.read() else{throw MsgPack.Malformed(at:0)}
        guard let body=root.first(where:{key($0.key)=="data"})?.value,case .map(let sections)=body
        else{throw MsgPack.Malformed(at:0)}
        var count=0
        let nodes=sections.map{node(label:key($0.key),path:key($0.key),value:$0.value,count:&count)}
        let modified=(try? FileManager.default.attributesOfItem(atPath:file.path))?[.modificationDate] as? Date
        return Loaded(sections:nodes,modified:modified,count:count)
    }

    static func key(_ v:MsgPack.Value)->String {
        switch v {
        case .str(let s):s
        case .int(let n):String(n)
        case .uint(let n):String(n)
        default:scalar(v).text
        }
    }

    /// Same text as the Python tool prints, so values can be compared at a glance.
    static func scalar(_ v:MsgPack.Value)->(text:String,kind:SaveNode.Kind) {
        switch v {
        case .str(let s):("'\(s)'",.text)
        case .int(let n):(String(n),.number(isInteger:true))
        case .uint(let n):(String(n),.number(isInteger:true))
        case .double(let d):(d.description,.number(isInteger:false))
        case .float(let f):(Double(f).description,.number(isInteger:false))
        case .bool(let b):(b ? "true":"false",.bool)
        case .null:("None",.null)
        case .bin(let n):("bin(\(n))",.other)
        case .ext(let t,let n):("ext(\(t), \(n) bájt)",.other)
        case .map(let m):("map(\(m.count))",.map)
        case .array(let a):("array(\(a.count))",.array)
        }
    }

    /// The `key` string of an item map (player.items elements), if any.
    static func itemKey(_ v:MsgPack.Value)->String? {
        guard case .map(let fields)=v,let k=fields.first(where:{key($0.key)=="key"}),case .str(let s)=k.value else{return nil}
        return s
    }

    private static func node(label:String,path:String,value:MsgPack.Value,count:inout Int)->SaveNode {
        count+=1
        switch value {
        case .map(let fields):
            let children=fields.map {node(label:key($0.key),path:"\(path).\(key($0.key))",value:$0.value,count:&count)}
            return SaveNode(id:path,path:path,label:label,itemName:nil,kind:.map,value:"map(\(fields.count))",children:children)
        case .array(let elements):
            let names=elements.map(itemKey)
            var seen:[String:Int]=[:]
            for case let name? in names {seen[name,default:0]+=1}
            let children=elements.enumerated().map {i,e in
                let name=names[i]
                // A key works as a path segment when it is unique, not a number and has no separators.
                let byKey=name.flatMap {n in seen[n]==1 && Int(n)==nil && !n.contains(".") && !n.contains("[") ? n:nil}
                return node(label:"[\(i)]",path:"\(path).\(byKey ?? String(i))",value:e,count:&count)
                    .named(name)
            }
            let preview=names.compactMap{$0}.prefix(4).joined(separator:", ")
            return SaveNode(id:path,path:path,label:label,itemName:nil,kind:.array,
                            value:"array(\(elements.count))"+(preview.isEmpty ? "":" [\(preview)\(elements.count>4 ? ", …":"")]"),children:children)
        default:
            let s=scalar(value)
            return SaveNode(id:path,path:path,label:label,itemName:nil,kind:s.kind,value:s.text,children:[])
        }
    }

    /// Mirrors RISKY_FIELDS and the timestamp/version heuristic of butcher-save-edit.py.
    static func riskNote(_ path:String)->String? {
        if path=="user.in_apps_bought_value_in_rewarded" {
            return L("VIP-szintet vezető mező (a játék 5000-nél jelzi a következő ugrást). Csak kis lépésekben, utána save-diff (371).",
                     "Drives the VIP level (the game shows the next jump at 5000). Small steps only, then save-diff (371).")
        }
        if ["_ts","timestamp","time","version"].contains(where:{path.lowercased().contains($0)}) {
            return L("Időbélyeg- vagy verziószerű mező: a módosítása kockázatos (366).","Timestamp or version-like field: changing it is risky (366).")
        }
        return nil
    }
}

private extension SaveNode {
    func named(_ name:String?)->SaveNode {
        SaveNode(id:id,path:path,label:label,itemName:name,kind:kind,value:value,children:children)
    }
}

/// Loads the save on demand, on a utility queue, never touching the collector.
@MainActor final class SaveTreeStore:ObservableObject {
    @Published private(set) var sections:[SaveNode]=[]
    @Published private(set) var modified:Date?
    @Published private(set) var count=0
    @Published private(set) var error:String?
    @Published private(set) var loading=false
    private(set) var index:[String:SaveNode]=[:]
    private(set) var parent:[String:String]=[:]

    func reload() {
        guard !loading else{return}
        loading=true
        Task.detached(priority:.utility) {
            let result=Result{try SaveTree.load()}
            await MainActor.run {[weak self] in
                guard let self else{return}
                loading=false
                switch result {
                case .success(let loaded):
                    sections=loaded.sections;modified=loaded.modified;count=loaded.count;error=nil
                    var index:[String:SaveNode]=[:],parent:[String:String]=[:]
                    func walk(_ n:SaveNode,_ up:String?) {index[n.id]=n;parent[n.id]=up;n.children.forEach{walk($0,n.id)}}
                    loaded.sections.forEach{walk($0,nil)}
                    self.index=index;self.parent=parent
                case .failure(let failure):
                    error=failure.localizedDescription
                }
            }
        }
    }
}

// MARK: - View

struct SaveTreeView:View {
    @ObservedObject var store:SaveTreeStore
    @State private var expanded:Set<String>=[]
    @State private var selection:String?
    @State private var query=""
    @State private var showHelp=false

    private struct Row:Identifiable {let node:SaveNode,depth:Int;var id:String {node.id}}

    var body:some View {
        HStack(spacing:0) {
            VStack(alignment:.leading,spacing:0) {
                header
                Divider()
                tree
            }
            .frame(minWidth:420,maxWidth:.infinity)
            Divider()
            SaveDetail(node:selection.flatMap{store.index[$0]},showHelp:$showHelp)
                .frame(width:380)
        }
        .onAppear {if store.sections.isEmpty {store.reload()}}
        .sheet(isPresented:$showHelp){SaveHelp(isPresented:$showHelp)}
    }

    private var header:some View {
        VStack(alignment:.leading,spacing:10) {
            SectionTitle(title:L("Mentés","Save"),
                         note:store.modified.map{L("game_data.bin · mentve: \(Format.dateTime($0)) · \(store.count) elem","game_data.bin · saved: \(Format.dateTime($0)) · \(store.count) nodes")})
            HStack(spacing:8) {
                TextField(L("Keresés kulcsra, útvonalra vagy értékre","Search key, path or value"),text:$query)
                    .textFieldStyle(.roundedBorder)
                Button {expanded=Set(store.index.values.filter(\.isContainer).map(\.id))} label:{Label(L("Mind ki","Expand all"),systemImage:"plus.square")}
                    .help(L("Minden szint kinyitása","Expand every level"))
                Button {expanded=[]} label:{Label(L("Mind be","Collapse all"),systemImage:"minus.square")}
                    .help(L("Minden szint becsukása","Collapse every level"))
                Button {store.reload()} label:{Label(L("Újraolvasás","Reload"),systemImage:"arrow.clockwise")}
                    .help(L("A mentés újraolvasása a lemezről","Read the save from disk again"))
                Button {showHelp=true} label:{Label(L("Súgó","Help"),systemImage:"questionmark.circle")}
            }
            .labelStyle(.iconOnly)
            if let error=store.error {
                Notice(icon:"exclamationmark.triangle.fill",tone:.bad,
                       text:L("A mentés nem olvasható: \(error) Ha engedély hiányzik: Rendszerbeállítások › Adatvédelem és biztonság › Teljes lemezhozzáférés › Butcher Hero Autoplayer.",
                              "The save can't be read: \(error) If access is missing: System Settings › Privacy & Security › Full Disk Access › Butcher Hero Autoplayer."))
            }
        }
        .padding(16)
    }

    private var tree:some View {
        let rows=visibleRows()
        return List(selection:$selection) {
            ForEach(rows) {row in
                SaveRow(node:row.node,depth:row.depth,expanded:isOpen(row.node),
                        highlight:query.isEmpty ? nil:query) {toggle(row.node)}
                    .tag(row.node.id)
            }
        }
        .listStyle(.plain)
        // Double click (and Return) opens/closes via the List's own primary action. A
        // tap gesture on the rows used to swallow most single clicks, so selecting a
        // row only worked about once in twenty tries (user report, 2026-12-01).
        .contextMenu(forSelectionType:String.self,menu:{_ in}) {ids in
            for id in ids {if let n=store.index[id] {toggle(n)}}
        }
        .onKeyPress(.rightArrow) {setOpen(true)}
        .onKeyPress(.leftArrow) {setOpen(false)}
        .font(.system(.body,design:.monospaced))
        .overlay {
            if store.loading && store.sections.isEmpty {ProgressView()}
            else if !query.isEmpty && rows.isEmpty {Text(L("Nincs találat","No match")).foregroundStyle(Theme.steel)}
        }
    }

    private func isOpen(_ n:SaveNode)->Bool {expanded.contains(n.id) || (!query.isEmpty && n.isContainer)}

    /// → opens, ← closes the selected group; ← on a closed node jumps to its parent.
    private func setOpen(_ open:Bool)->KeyPress.Result {
        guard let id=selection,let n=store.index[id] else{return .ignored}
        if n.isContainer && expanded.contains(id) != open {
            if open {expanded.insert(id)} else {expanded.remove(id)}
            return .handled
        }
        if !open,let up=store.parent[id] {selection=up;return .handled}
        return .ignored
    }

    private func toggle(_ n:SaveNode) {
        guard n.isContainer else{return}
        if expanded.contains(n.id) {expanded.remove(n.id)} else {expanded.insert(n.id)}
    }

    /// Without a query: the expanded tree. With a query: every match plus its ancestors.
    private func visibleRows()->[Row] {
        var rows:[Row]=[]
        let q=query.trimmingCharacters(in:.whitespaces).lowercased()
        if q.isEmpty {
            func walk(_ n:SaveNode,_ d:Int) {rows.append(Row(node:n,depth:d));if expanded.contains(n.id) {n.children.forEach{walk($0,d+1)}}}
            store.sections.forEach{walk($0,0)}
            return rows
        }
        // keep: nodes that match or have a matching descendant
        func matches(_ n:SaveNode)->Bool {
            n.path.lowercased().contains(q) || n.label.lowercased().contains(q) ||
            (!n.isContainer && n.value.lowercased().contains(q)) || (n.itemName?.lowercased().contains(q) ?? false)
        }
        func walk(_ n:SaveNode,_ d:Int)->[Row] {
            let below=n.children.flatMap{walk($0,d+1)}
            if matches(n) {
                // A matching container shows itself; open it with the arrow (or Expand all) to see inside.
                return [Row(node:n,depth:d)]+(expanded.contains(n.id) ? n.children.flatMap{all($0,d+1)}:below)
            }
            return below.isEmpty ? []:[Row(node:n,depth:d)]+below
        }
        func all(_ n:SaveNode,_ d:Int)->[Row] {[Row(node:n,depth:d)]+n.children.flatMap{all($0,d+1)}}
        return store.sections.flatMap{walk($0,0)}
    }
}

private struct SaveRow:View {
    let node:SaveNode,depth:Int,expanded:Bool,highlight:String?
    let toggle:()->Void
    var body:some View {
        HStack(spacing:4) {
            Spacer().frame(width:CGFloat(depth)*16)
            Group {
                if node.isContainer {
                    // A plain Button: it handles only its own 14 pt, the rest of the row
                    // keeps the List's native click-to-select.
                    Button(action:toggle) {
                        Image(systemName:expanded ? "chevron.down":"chevron.right")
                            .font(.system(size:10,weight:.bold)).foregroundStyle(Theme.steel)
                            .frame(width:14,height:14).contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                } else {Color.clear.frame(width:14,height:14)}
            }
            Text(node.label).fontWeight(.semibold).foregroundStyle(node.label.hasPrefix("[") ? Theme.steel:Color.cyan.opacity(0.9))
            if let name=node.itemName {Text(name).fontWeight(.bold).foregroundStyle(Color.purple)}
            Text(node.isContainer ? (expanded ? "":node.value):node.value)
                .foregroundStyle(color)
                .lineLimit(1).truncationMode(.tail)
            Spacer(minLength:0)
        }
    }
    private var color:Color {
        switch node.kind {
        case .number:Color.orange
        case .text:Color.green
        case .bool:Color.purple
        case .null,.other,.map,.array:Theme.steel
        }
    }
}

/// Right-hand panel: the selected field, and the command that changes it.
private struct SaveDetail:View {
    let node:SaveNode?
    @Binding var showHelp:Bool
    @State private var newValue="+1"

    var body:some View {
        ScrollView {
            VStack(alignment:.leading,spacing:14) {
                if let node {selected(node)} else {
                    Text(L("Válassz ki egy mezőt","Select a field")).font(Theme.display(22))
                    Text(L("Kattints egy sorra: itt látod az útvonalát és — szám mezőnél — a módosító parancsot a Terminálhoz. A nyíl, dupla kattintás vagy a → / ← billentyű nyit/csuk.",
                           "Click a row to see its path and, for a number, the Terminal command that changes it. The arrow, a double click or → / ← opens/closes."))
                        .font(.callout).foregroundStyle(Theme.steel)
                    Button(L("Hogyan módosítok egy értéket?","How do I change a value?")){showHelp=true}
                }
            }
            .padding(16)
            .frame(maxWidth:.infinity,alignment:.leading)
        }
    }

    @ViewBuilder private func selected(_ node:SaveNode)->some View {
        Text(node.itemName ?? node.label).font(Theme.display(22)).lineLimit(2)
        field(L("Útvonal","Path"),node.path)
        field(L("Érték","Value"),node.value)
        if node.isNumber {
            if let risk=SaveTree.riskNote(node.path) {Notice(icon:"exclamationmark.triangle.fill",tone:.bad,text:risk)}
            VStack(alignment:.leading,spacing:6) {
                Text(L("Új érték","New value")).font(.caption.weight(.semibold)).foregroundStyle(Theme.steel)
                TextField("+1",text:$newValue).textFieldStyle(.roundedBorder).font(.system(.body,design:.monospaced))
                Text(L("N = pontos érték, +N / -N = ennyivel több/kevesebb; tört csak tört mezőn (pl. +0.5).",
                       "N = exact value, +N / -N = add/subtract; fractions only on fractional fields (e.g. +0.5)."))
                    .font(.caption).foregroundStyle(Theme.steel)
                if let problem=valueProblem(node) {Text(problem).font(.caption).foregroundStyle(Theme.blood)}
            }
            command(L("Módosítás","Change"),SaveCommands.setField(node.path,valueText))
            if let item=SaveCommands.copiesItem(node.path) {
                command(L("Ugyanez rövidebben","Same, shorter"),SaveCommands.make("save-copies ITEM=\(SaveCommands.quote(item)) COUNT=\(valueText)"))
            }
            command(L("Utána: mi változott?","Afterwards: what changed?"),SaveCommands.make("save-diff"))
            command(L("Visszavonás (legutóbbi backup)","Undo (latest backup)"),SaveCommands.make("save-revert"))
            Text(L("A parancs előtt zárd be a játékot. A Terminálnak Teljes lemezhozzáférés kell. Minden írás előtt automatikus backup készül.",
                   "Quit the game first. Terminal needs Full Disk Access. A backup is made before every write."))
                .font(.caption).foregroundStyle(Theme.steel)
        } else if node.isContainer {
            Text(L("Ez egy csoport (\(node.value)). Nyisd ki, és válassz benne egy szám mezőt.","This is a group (\(node.value)). Open it and pick a number inside."))
                .font(.callout).foregroundStyle(Theme.steel)
            command(L("Ugyanez a Terminálban","The same in Terminal"),SaveCommands.make("save-tree SECTION=\(SaveCommands.quote(node.path))"))
        } else {
            Text(L("Ez nem szám (szöveg, igaz/hamis vagy üres): a mentésszerkesztő csak számot ír át.",
                   "This is not a number (text, true/false or empty): the save editor only writes numbers."))
                .font(.callout).foregroundStyle(Theme.steel)
        }
    }

    private var valueText:String {newValue.trimmingCharacters(in:.whitespaces).isEmpty ? "+1":newValue.trimmingCharacters(in:.whitespaces)}

    private func valueProblem(_ node:SaveNode)->String? {
        let v=valueText
        guard v.range(of:#"^[+-]?\d+(\.\d+)?$"#,options:.regularExpression) != nil else {
            return L("Nem szám: N, +N vagy -N kell.","Not a number: use N, +N or -N.")
        }
        if case .number(let isInteger)=node.kind,isInteger,v.contains("."),!(v.hasSuffix(".0")) {
            return L("Egész mező: tört értéket a szkript elutasít.","Integer field: the script rejects a fraction.")
        }
        return nil
    }

    private func field(_ title:String,_ value:String)->some View {
        VStack(alignment:.leading,spacing:3) {
            Text(title).font(.caption.weight(.semibold)).foregroundStyle(Theme.steel)
            Text(value).font(.system(.callout,design:.monospaced)).textSelection(.enabled)
        }
    }

    private func command(_ title:String,_ text:String)->some View {
        VStack(alignment:.leading,spacing:4) {
            HStack {
                Text(title).font(.caption.weight(.semibold)).foregroundStyle(Theme.steel)
                Spacer()
                Button {
                    NSPasteboard.general.clearContents()
                    NSPasteboard.general.setString(text,forType:.string)
                } label:{Label(L("Másolás","Copy"),systemImage:"doc.on.doc")}
                    .buttonStyle(.borderless).labelStyle(.iconOnly).help(L("Parancs másolása","Copy command"))
            }
            Text(text).font(.system(.callout,design:.monospaced)).textSelection(.enabled)
                .padding(8).frame(maxWidth:.infinity,alignment:.leading)
                .background(RoundedRectangle(cornerRadius:6).fill(Color(nsColor:.underPageBackgroundColor)))
        }
    }
}

/// Commands for scripts/butcher-save-edit.py via the repository Makefile.
enum SaveCommands {
    /// The checkout the app was built from (written into Info.plist by scripts/build-app.sh).
    static let repository:String? = Bundle.main.object(forInfoDictionaryKey:"ButcherHeroRepository") as? String

    static func quote(_ s:String)->String {
        s.allSatisfy({$0.isLetter || $0.isNumber || "._-/+".contains($0)}) && !s.isEmpty ? s:"'"+s.replacingOccurrences(of:"'",with:"'\\''")+"'"
    }
    static func make(_ target:String)->String {
        "make -C \(repository.map(quote) ?? "<projektmappa>") \(target)"
    }
    static func setField(_ path:String,_ value:String)->String {
        make("save-field FIELD=\(quote(path)) COUNT=\(quote(value))")
    }
    /// player.items.<key>.copies → the item key, for the shorter save-copies form.
    static func copiesItem(_ path:String)->String? {
        let parts=path.split(separator:".").map(String.init)
        guard parts.count==4,parts[0]=="player",parts[1]=="items",parts[3]=="copies",Int(parts[2])==nil else{return nil}
        return parts[2]
    }
}

private struct SaveHelp:View {
    @Binding var isPresented:Bool
    var body:some View {
        VStack(alignment:.leading,spacing:12) {
            Text(L("Érték módosítása a mentésben","Changing a value in the save")).font(Theme.display(26))
            Group {
                Text(L("1. Keresd meg a mezőt a fában, és jelöld ki. A jobb oldalon megjelenik az útvonala és a kész parancs.",
                       "1. Find the field in the tree and select it. Its path and the ready command appear on the right."))
                Text(L("2. Írd be az új értéket: 350 (pontos érték), +10 vagy -10 (relatív). Tört (pl. +0.5) csak tört mezőn.",
                       "2. Enter the new value: 350 (exact), +10 or -10 (relative). Fractions (e.g. +0.5) only on fractional fields."))
                Text(L("3. Zárd be a játékot, másold ki a parancsot, és futtasd a Terminálban. A Terminálnak Teljes lemezhozzáférés kell (Rendszerbeállítások › Adatvédelem és biztonság).",
                       "3. Quit the game, copy the command and run it in Terminal. Terminal needs Full Disk Access (System Settings › Privacy & Security)."))
                Text(L("4. Ellenőrzés: make save-diff (csak a módosított mező változhatott). Visszavonás: make save-revert.",
                       "4. Check: make save-diff (only the edited field should change). Undo: make save-revert."))
                Text(L("5. Indítsd el a játékot, és hagyd, hogy elmentse és feltöltse az állapotot (365).",
                       "5. Start the game and let it save and upload the state (365)."))
            }
            .font(.callout).fixedSize(horizontal:false,vertical:true)
            Divider()
            Text(L("Útvonal: szekció.mező.almező; tárgyak a kulcsukkal (player.items.gem_ring.copies), más tömbelemek indexszel (crystals.slots.0). Csak szám írható; szöveg, igaz/hamis nem.",
                   "Path: section.field.subfield; items by key (player.items.gem_ring.copies), other array elements by index (crystals.slots.0). Only numbers can be written; not text or true/false."))
                .font(.callout).foregroundStyle(Theme.steel).fixedSize(horizontal:false,vertical:true)
            Text(L("Minden parancs listája: make (a projektmappában).","All commands: make (in the project folder)."))
                .font(.callout).foregroundStyle(Theme.steel)
            HStack {Spacer();Button(L("Rendben","OK")){isPresented=false}.keyboardShortcut(.defaultAction)}
        }
        .padding(24).frame(width:520)
    }
}
