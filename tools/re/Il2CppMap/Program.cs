// Il2CppMap: reads Cpp2IL "dummydll + attributeinjector" output and writes a JSONL map
// of every type (fields with offsets) and every method (RVA, length, signature).
//
// Usage: Il2CppMap <cpp2il_out_dir> <output.jsonl>
//        Il2CppMap globals <game_dir> <output.jsonl>   (see Globals.cs)

using System.Globalization;
using System.Text.Json;
using Mono.Cecil;

if (args.Length == 3 && args[0] == "globals")
{
    return Il2CppMapTool.Globals.Run(args[1], args[2]);
}

if (args.Length != 2)
{
    Console.Error.WriteLine("usage: Il2CppMap <cpp2il_out_dir> <output.jsonl>");
    Console.Error.WriteLine("       Il2CppMap globals <game_dir> <output.jsonl>");
    return 2;
}

var inputDir = args[0];
var outputPath = args[1];

var resolver = new DefaultAssemblyResolver();
resolver.AddSearchDirectory(inputDir);
var readerParams = new ReaderParameters { AssemblyResolver = resolver, ReadingMode = ReadingMode.Deferred };

var jsonOpts = new JsonSerializerOptions { WriteIndented = false };
int typeCount = 0, methodCount = 0, methodWithRva = 0;

using (var output = new StreamWriter(outputPath, false, new System.Text.UTF8Encoding(false)))
{
    foreach (var dll in Directory.GetFiles(inputDir, "*.dll").OrderBy(p => p, StringComparer.Ordinal))
    {
        AssemblyDefinition asm;
        try
        {
            asm = AssemblyDefinition.ReadAssembly(dll, readerParams);
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"skip {Path.GetFileName(dll)}: {ex.Message}");
            continue;
        }

        var asmName = asm.Name.Name;
        foreach (var type in asm.MainModule.GetTypes())
        {
            if (type.Name == "<Module>") continue;
            typeCount++;
            var fields = new List<object>();
            foreach (var f in type.Fields)
            {
                fields.Add(new
                {
                    name = f.Name,
                    type = TypeName(f.FieldType),
                    vt = IsValueType(f.FieldType),
                    st = f.IsStatic,
                    lit = f.HasConstant,
                    off = ParseHex(GetAttrValue(f, "FieldOffsetAttribute", "Offset")),
                });
            }

            string? enumUnderlying = null;
            if (type.IsEnum)
            {
                var vf = type.Fields.FirstOrDefault(x => !x.IsStatic);
                enumUnderlying = vf?.FieldType.FullName;
            }

            output.WriteLine(JsonSerializer.Serialize(new
            {
                k = "type",
                asm = asmName,
                full = type.FullName,
                ns = type.Namespace,
                name = type.Name,
                decl = type.DeclaringType?.FullName,
                @base = type.BaseType?.FullName,
                vt = type.IsValueType,
                @enum = type.IsEnum,
                eu = enumUnderlying,
                iface = type.IsInterface,
                gen = type.HasGenericParameters,
                fields,
            }, jsonOpts));

            foreach (var m in type.Methods)
            {
                methodCount++;
                var rva = ParseHex(GetAttrValue(m, "AddressAttribute", "RVA"));
                var len = ParseHex(GetAttrValue(m, "AddressAttribute", "Length"));
                if (rva is not null) methodWithRva++;
                output.WriteLine(JsonSerializer.Serialize(new
                {
                    k = "method",
                    asm = asmName,
                    type = type.FullName,
                    name = m.Name,
                    rva,
                    len,
                    st = m.IsStatic,
                    ctor = m.IsConstructor,
                    virt = m.IsVirtual,
                    gen = m.HasGenericParameters,
                    ret = TypeName(m.ReturnType),
                    retvt = IsValueType(m.ReturnType),
                    pars = m.Parameters.Select(p => new
                    {
                        name = p.Name,
                        type = TypeName(p.ParameterType),
                        vt = IsValueType(p.ParameterType),
                        byref = p.ParameterType.IsByReference,
                    }).ToArray(),
                    token = GetAttrValue(m, "TokenAttribute", "Token"),
                }, jsonOpts));
            }
        }
    }
}

Console.WriteLine($"types={typeCount} methods={methodCount} methods_with_rva={methodWithRva}");
return 0;

static string TypeName(TypeReference t) => t.FullName;

static bool IsValueType(TypeReference t)
{
    if (t.IsByReference || t.IsPointer || t.IsArray) return false;
    if (t.IsGenericParameter) return false;
    try
    {
        var def = t.Resolve();
        if (def is not null) return def.IsValueType;
    }
    catch
    {
        // unresolved reference: fall back to the reference flag
    }
    return t.IsValueType;
}

static string? GetAttrValue(ICustomAttributeProvider provider, string attrName, string key)
{
    if (!provider.HasCustomAttributes) return null;
    foreach (var ca in provider.CustomAttributes)
    {
        if (ca.AttributeType.Name != attrName) continue;
        foreach (var f in ca.Fields)
            if (f.Name == key) return f.Argument.Value?.ToString();
        foreach (var p in ca.Properties)
            if (p.Name == key) return p.Argument.Value?.ToString();
    }
    return null;
}

static long? ParseHex(string? s)
{
    if (string.IsNullOrEmpty(s)) return null;
    if (s.StartsWith("0x", StringComparison.OrdinalIgnoreCase)) s = s[2..];
    return long.TryParse(s, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var v) ? v : null;
}
