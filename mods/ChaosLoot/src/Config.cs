using System.Globalization;
using MelonLoader;
using MelonLoader.Utils;
using UnityEngine;

namespace ChaosLoot
{
    /// Settings from UserData\ChaosLoot.ini. The file is created with defaults on first run.
    internal sealed class Config
    {
        public KeyCode ScatterKey = KeyCode.F9;
        public KeyCode UndoKey = KeyCode.F10;
        public KeyCode HouseKey = KeyCode.F8;
        public KeyCode FurnishKey = KeyCode.F7;
        public float MoveChance = 100f;
        public float FurnitureChance = 75f;
        public int Attempts = 80;
        private string automaticSaves = "";

        private const string Template =
@"; ChaosLoot (prototype)
; Changes take effect after restarting the game.

[Automatic]
; In which saves a building changes by itself when you enter it for the first time: new furniture layout,
; scattered items. Names separated by commas, e.g. sandbox23, or * for all. Empty: never.
; Buildings already visited in a save are left alone.
Saves =

[Keys]
ScatterKey = F9
UndoKey = F10
; Gives the house a new furniture layout. It is saved with the game and cannot be undone.
FurnishKey = F7
; Testing only: goes to the next house.
HouseKey = F8

[Scatter]
; Chance, in percent, that an item changes its place.
MoveChance = 100
; How often a place on furniture is tried before the floor, in percent. Every piece is equally likely.
FurnitureChance = 75
; How many random places to try for one item before leaving it where it was.
Attempts = 80
";

        public static Config Load(MelonLogger.Instance log)
        {
            var config = new Config();
            string path = Path.Combine(MelonEnvironment.UserDataDirectory, "ChaosLoot.ini");
            try
            {
                if (!File.Exists(path)) File.WriteAllText(path, Template);
                foreach (string raw in File.ReadAllLines(path))
                {
                    string line = raw.Trim();
                    int split = line.IndexOf('=');
                    if (split < 0 || line.StartsWith(";") || line.StartsWith("#")) continue;
                    string key = line[..split].Trim();
                    string value = line[(split + 1)..].Trim();
                    if (!config.Apply(key, value)) log.Warning($"ChaosLoot.ini: ignored '{line}'");
                }
            }
            catch (Exception e)
            {
                log.Error($"ChaosLoot.ini could not be read, using defaults: {e.Message}");
            }
            return config;
        }

        public bool IsAutomatic(string save) => automaticSaves.Split(',').Select(s => s.Trim())
            .Any(s => s == "*" || s.Length > 0 && s.Equals(save, StringComparison.OrdinalIgnoreCase));

        private bool Apply(string key, string value)
        {
            switch (key.ToLowerInvariant())
            {
                case "saves":
                    automaticSaves = value;
                    return true;
                case "scatterkey": return Enum.TryParse(value, true, out ScatterKey);
                case "undokey": return Enum.TryParse(value, true, out UndoKey);
                case "furnishkey": return Enum.TryParse(value, true, out FurnishKey);
                case "housekey": return Enum.TryParse(value, true, out HouseKey);
                case "movechance": return TryPercent(value, ref MoveChance);
                case "furniturechance": return TryPercent(value, ref FurnitureChance);
                case "attempts":
                    if (!int.TryParse(value, out int count)) return false;
                    Attempts = Math.Clamp(count, 1, 1000);
                    return true;
                default: return false;
            }
        }

        private static bool TryPercent(string value, ref float target)
        {
            if (!float.TryParse(value.Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out float parsed))
                return false;
            target = Math.Clamp(parsed, 0f, 100f);
            return true;
        }
    }
}
