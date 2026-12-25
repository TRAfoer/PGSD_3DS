using System.Security.Cryptography;
using CUE4Parse.FileProvider;
using CUE4Parse.MappingsProvider.Usmap;
using CUE4Parse.UE4.Versions;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using Serilog;

if (args.Length < 3) {
    Console.Error.WriteLine("CueDump <Paks> <Mappings.usmap> <out-dir> [package-list.json]");
    return 2;
}
Log.Logger = new LoggerConfiguration().MinimumLevel.Warning().WriteTo.Console().CreateLogger();
CUE4Parse.Globals.FatalObjectSerializationErrors = true;
var provider = new DefaultFileProvider(args[0], SearchOption.TopDirectoryOnly,
    new VersionContainer(EGame.GAME_UE5_8), StringComparer.OrdinalIgnoreCase);
provider.MappingsContainer = new FileUsmapTypeMappingsProvider(args[1]);
provider.ReadShaderMaps = args.Contains("--shader-maps");
provider.ReadScriptData = args.Contains("--scripts");
provider.Initialize();
provider.Mount();
provider.PostMount();
Directory.CreateDirectory(args[2]);
var packages = args.Length > 3
    ? JArray.Parse(File.ReadAllText(args[3])).Values<string>().Where(x => x != null).Cast<string>().ToArray()
    : provider.Files.Keys.Where(x => x.EndsWith(".uasset") || x.EndsWith(".umap")).ToArray();
var report = new JObject();
foreach (var path in packages) {
    try {
        var package = provider.LoadPackage(path);
        var objects = new JArray();
        var errors = new JArray();
        for (int i=0; i<package.ExportMapLength; ++i) {
            try {
                objects.Add(JToken.FromObject(package.GetExport(i)!));
            } catch (Exception error) {
                objects.Add(new JObject { ["Type"] = "ParseError", ["ExportIndex"] = i, ["Error"] = error.ToString() });
                errors.Add(new JObject { ["export"] = i, ["error"] = error.ToString() });
            }
        }
        var text = objects.ToString(Formatting.Indented);
        var id = Convert.ToHexString(SHA1.HashData(System.Text.Encoding.UTF8.GetBytes(path))).ToLowerInvariant()[..16];
        File.WriteAllText(Path.Combine(args[2], id+".json"), text);
        report[path] = new JObject { ["file"] = id+".json", ["exports"] = objects.Count,
            ["status"] = errors.Count == 0 ? "exported" : "partial", ["errors"] = errors };
        Console.WriteLine($"{(errors.Count==0 ? "OK" : "PARTIAL")} {path}: {objects.Count}, errors {errors.Count}");
    } catch(Exception error) {
        report[path] = new JObject { ["status"] = "error", ["error"] = error.ToString() };
        Console.WriteLine($"ERROR {path}: {error.Message}");
    }
    File.WriteAllText(Path.Combine(args[2], "index.json"), report.ToString(Formatting.Indented));
}
return report.Properties().Any(p => (string?)p.Value["status"] != "exported") ? 1 : 0;
