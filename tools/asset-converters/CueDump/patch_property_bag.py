"""Apply our bounded property-bag reader to the local Apache-licensed parser."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
target = ROOT / ".local/thirdparty/CUE4Parse/CUE4Parse/UE4/Objects/StructUtils/FInstancedPropertyBag.cs"
source = target.read_text(encoding="utf8")
if "public string SerializedDataHex" not in source:
    source = source.replace("    public int SerialSize;", """    public int SerialSize;
    public string SerializedDataHex = "";
    public Dictionary<string, CUE4Parse.UE4.Assets.Objects.FStructFallback>? Values;
    public string? ValueDecodeError;""")
    source = source.replace("        Ar.Position += SerialSize;", """        var dataStart = Ar.Position;
        SerializedDataHex = Convert.ToHexString(Ar.ReadBytes(SerialSize));
        if (SerialSize > 0 && PropertyDescs.All(d => d.ValueType == EPropertyBagPropertyType.Struct && d.ContainerTypes.Types.Length == 0))
        {
            try
            {
                Ar.Position = dataStart;
                var header = new CUE4Parse.UE4.Assets.Objects.Unversioned.FUnversionedHeader(Ar);
                Values = new();
                if (header.HasValues)
                {
                    using var iterator = new CUE4Parse.UE4.Assets.Objects.Unversioned.FIterator(header);
                    do
                    {
                        var (index, nonzero) = iterator.Current;
                        if (index >= PropertyDescs.Length) throw new InvalidDataException("Bag property index outside descriptors");
                        var desc = PropertyDescs[index];
                        if (nonzero)
                        {
                            var typeName = desc.ValueTypeObject.ResolvedObject?.Name.Text ?? throw new InvalidDataException("Missing bag struct type");
                            Values[desc.Name.Text] = new CUE4Parse.UE4.Assets.Objects.FStructFallback(Ar, typeName);
                        }
                    } while (iterator.MoveNext());
                }
                if (Ar.Position != dataStart + SerialSize) throw new InvalidDataException("Bag value byte count mismatch");
            }
            catch (Exception error)
            {
                Values = null;
                ValueDecodeError = error.Message;
            }
        }
        Ar.Position = dataStart + SerialSize;""")
    target.write_text(source, encoding="utf8")
    print("Patched bounded camera property-bag values")
else:
    print("Property-bag patch already present")

if "Dictionary<string, CUE4Parse.UE4.Assets.Objects.FStructFallback>? Values" in source:
    source = source.replace("Dictionary<string, CUE4Parse.UE4.Assets.Objects.FStructFallback>? Values", "Dictionary<string, object?>? Values")
    source = source.replace("PropertyDescs.All(d => d.ValueType == EPropertyBagPropertyType.Struct && d.ContainerTypes.Types.Length == 0)",
                            "PropertyDescs.All(d => d.ContainerTypes.Types.Length == 0)")
    source = source.replace("""                            var typeName = desc.ValueTypeObject.ResolvedObject?.Name.Text ?? throw new InvalidDataException("Missing bag struct type");
                            Values[desc.Name.Text] = new CUE4Parse.UE4.Assets.Objects.FStructFallback(Ar, typeName);""", """                            Values[desc.Name.Text] = desc.ValueType switch
                            {
                                EPropertyBagPropertyType.Struct => new CUE4Parse.UE4.Assets.Objects.FStructFallback(Ar,
                                    desc.ValueTypeObject.ResolvedObject?.Name.Text ?? throw new InvalidDataException("Missing bag struct type")),
                                EPropertyBagPropertyType.Float => Ar.Read<float>(),
                                EPropertyBagPropertyType.Double => Ar.Read<double>(),
                                EPropertyBagPropertyType.Byte => Ar.Read<byte>(),
                                EPropertyBagPropertyType.Bool => Ar.Read<byte>() != 0,
                                EPropertyBagPropertyType.Int32 => Ar.Read<int>(),
                                EPropertyBagPropertyType.UInt32 => Ar.Read<uint>(),
                                EPropertyBagPropertyType.Int64 => Ar.Read<long>(),
                                EPropertyBagPropertyType.UInt64 => Ar.Read<ulong>(),
                                EPropertyBagPropertyType.Name => Ar.ReadFName(),
                                EPropertyBagPropertyType.String => Ar.ReadFString(),
                                EPropertyBagPropertyType.Object or EPropertyBagPropertyType.Class => new FPackageIndex(Ar),
                                _ => throw new NotSupportedException("Unsupported bag value type " + desc.ValueType)
                            };""")
    target.write_text(source, encoding="utf8")
    print("Enabled primitive property-bag values")
