using System.Reflection;
using Il2Cpp;
using MelonLoader;
using UnityEngine;

[assembly: AssemblyTitle("ChaosLoot")]
[assembly: AssemblyVersion("0.1.0")]
[assembly: AssemblyFileVersion("0.1.0")]
[assembly: MelonInfo(typeof(ChaosLoot.Main), "ChaosLoot", "0.1.0", "buk", null)]
[assembly: MelonGame("Hinterland", "TheLongDark")]

namespace ChaosLoot
{
    /// Prototype: nothing happens on its own, everything waits for a hotkey.
    public sealed class Main : MelonMod
    {
        private Config config;
        private Scatterer scatterer;
        private HouseTeleport teleport;

        public override void OnInitializeMelon()
        {
            config = Config.Load(LoggerInstance);
            scatterer = new Scatterer(config, LoggerInstance);
            teleport = new HouseTeleport(LoggerInstance);
            LoggerInstance.Msg($"Loaded. {config.HouseKey} = go to a house, {config.ScatterKey} = scatter items, {config.UndoKey} = undo");
        }

        public override void OnUpdate()
        {
            try
            {
                string message = teleport.IsBusy ? teleport.Update() : HandleKeys();
                if (message == null) return;
                LoggerInstance.Msg(message);
                HUDMessage.AddMessage("ChaosLoot: " + message, 5f, true, true);
            }
            catch (Exception e)
            {
                LoggerInstance.Error(e);
            }
        }

        private string HandleKeys()
        {
            Func<string> action =
                Input.GetKeyDown(config.HouseKey) ? teleport.Go
                : Input.GetKeyDown(config.ScatterKey) ? scatterer.Scatter
                : Input.GetKeyDown(config.UndoKey) ? scatterer.Undo
                : null;
            if (action == null || GameManager.IsMainMenuActive() || GameManager.GetPlayerTransform() == null) return null;
            return action();
        }
    }
}
