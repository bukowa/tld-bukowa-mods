// Globals: names for things the Cpp2IL dummy DLLs do not carry:
//  - concrete generic method instances (e.g. List<string>.Add) by native address,
//  - metadata-usage globals in .data (TypeInfo / MethodInfo / FieldInfo / string literals).
//
// Output JSONL:
//  {"k":"generic","addr":<va>,"names":["..."]}
//  {"k":"global","addr":<va>,"kind":"TypeInfo|Type|MethodDef|FieldInfo|StringLiteral|MethodRef","name":"..."}

using System.Reflection.PortableExecutable;
using System.Text.Json;
using LibCpp2IL;

namespace Il2CppMapTool;

public static class Globals
{
    public static int Run(string gameDir, string outputPath)
    {
        var pePath = Path.Combine(gameDir, "GameAssembly.dll");
        var dataDir = Directory.GetDirectories(gameDir, "*_Data").First();
        var metaPath = Path.Combine(dataDir, "il2cpp_data", "Metadata", "global-metadata.dat");
        var unityVersion = LibCpp2IlMain.DetermineUnityVersion(Path.Combine(gameDir, "UnityPlayer.dll"), dataDir);
        Console.WriteLine($"unity {unityVersion}");

        LibCpp2IlMain.Settings.AllowManualMetadataAndCodeRegInput = false;
        if (!LibCpp2IlMain.LoadFromFile(pePath, metaPath, unityVersion))
        {
            Console.Error.WriteLine("LibCpp2IL failed to load the binary/metadata");
            return 1;
        }

        var binary = LibCpp2IlMain.Binary!;
        var jsonOpts = new JsonSerializerOptions { WriteIndented = false };
        int generics = 0, globals = 0;
        var kinds = new Dictionary<string, int>();

        using var output = new StreamWriter(outputPath, false, new System.Text.UTF8Encoding(false));

        foreach (var (addr, refs) in binary.ConcreteGenericImplementationsByAddress)
        {
            var names = refs.Select(SafeName).Where(n => n is not null).Distinct().Take(8).ToArray();
            if (names.Length == 0) continue;
            output.WriteLine(JsonSerializer.Serialize(new { k = "generic", addr, names }, jsonOpts));
            generics++;
        }

        using var peStream = File.OpenRead(pePath);
        using var pe = new PEReader(peStream);
        var imageBase = pe.PEHeaders.PEHeader!.ImageBase;
        foreach (var section in pe.PEHeaders.SectionHeaders)
        {
            if (section.Name != ".data") continue;
            var start = imageBase + (ulong)section.VirtualAddress;
            var size = (ulong)Math.Min(section.SizeOfRawData, section.VirtualSize);
            for (ulong va = start; va + 8 <= start + size; va += 8)
            {
                ulong raw;
                try { raw = binary.ReadPointerAtVirtualAddress(va); }
                catch { continue; }
                // post-27 encoding: (type << 29) | (index << 1) | 1, upper 32 bits clear
                if ((raw >> 32) != 0 || (raw & 1) == 0 || raw == 1) continue;
                var usage = LibCpp2IlGlobalMapper.CheckForPost27GlobalAt(va);
                if (usage is null) continue;
                string? name;
                try { name = Describe(usage); }
                catch { continue; }
                if (string.IsNullOrEmpty(name)) continue;
                var kind = usage.Type.ToString();
                kinds[kind] = kinds.GetValueOrDefault(kind) + 1;
                output.WriteLine(JsonSerializer.Serialize(new { k = "global", addr = va, kind, name }, jsonOpts));
                globals++;
            }
        }

        int statics = 0, vtables = 0;
        foreach (var typeDef in LibCpp2IlMain.TheMetadata!.typeDefs)
        {
            string? full;
            try { full = CecilName(typeDef); }
            catch { continue; }
            if (full is null) continue;

            try
            {
                var infos = typeDef.FieldInfos;
                if (infos is not null)
                {
                    var st = infos
                        .Where(f => f.Attributes.HasFlag(System.Reflection.FieldAttributes.Static)
                                    && !f.Attributes.HasFlag(System.Reflection.FieldAttributes.Literal)
                                    && f.FieldOffset >= 0)
                        .Select(f => new { name = f.Field.Name, off = f.FieldOffset })
                        .ToArray();
                    if (st.Length > 0)
                    {
                        output.WriteLine(JsonSerializer.Serialize(new { k = "statics", type = full, fields = st }, jsonOpts));
                        statics++;
                    }
                }
            }
            catch { /* ignore broken type */ }

            try
            {
                if (typeDef.VtableCount > 0)
                {
                    var slots = typeDef.VTable.Select(SlotName).ToArray();
                    output.WriteLine(JsonSerializer.Serialize(new { k = "vtable", type = full, slots }, jsonOpts));
                    vtables++;
                }
            }
            catch { /* ignore broken vtable */ }
        }

        Console.WriteLine($"statics={statics} vtables={vtables}");
        Console.WriteLine($"generic_instances={generics} globals={globals} " +
                          string.Join(" ", kinds.Select(kv => $"{kv.Key}={kv.Value}")));
        return 0;
    }

    /// <summary>Type name in Mono.Cecil format: "Namespace.Outer/Inner".</summary>
    private static string? CecilName(LibCpp2IL.Metadata.Il2CppTypeDefinition t)
    {
        var chain = new List<LibCpp2IL.Metadata.Il2CppTypeDefinition>();
        for (var cur = t; cur is not null; cur = cur.DeclaringType) chain.Add(cur);
        chain.Reverse();
        var outer = chain[0];
        var head = string.IsNullOrEmpty(outer.Namespace) ? outer.Name : $"{outer.Namespace}.{outer.Name}";
        return string.Join("/", new[] { head }.Concat(chain.Skip(1).Select(c => c.Name)));
    }

    private static string? SlotName(MetadataUsage? usage)
    {
        if (usage is null) return null;
        try
        {
            return usage.Type switch
            {
                MetadataUsageType.MethodDef => usage.AsMethod()?.Name,
                MetadataUsageType.MethodRef => usage.AsGenericMethodRef()?.BaseMethod?.Name,
                _ => null,
            };
        }
        catch { return null; }
    }

    private static string? SafeName(Cpp2IlMethodRef r)
    {
        try { return r.ToString(); }
        catch { return null; }
    }

    private static string? Describe(MetadataUsage usage)
    {
        switch (usage.Type)
        {
            case MetadataUsageType.TypeInfo:
            case MetadataUsageType.Type:
                return usage.AsType()?.ToString();
            case MetadataUsageType.MethodDef:
            {
                var m = usage.AsMethod();
                return m is null ? null : $"{m.DeclaringType?.FullName}.{m.Name}";
            }
            case MetadataUsageType.FieldInfo:
            {
                var f = usage.AsField();
                return f?.Name;
            }
            case MetadataUsageType.StringLiteral:
                return usage.AsLiteral();
            case MetadataUsageType.MethodRef:
                return usage.AsGenericMethodRef()?.ToString();
            default:
                return null;
        }
    }
}
