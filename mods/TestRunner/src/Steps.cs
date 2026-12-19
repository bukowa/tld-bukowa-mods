using System.Collections;
using System.Globalization;
using System.Reflection;
using System.Text.RegularExpressions;

namespace TestRunner
{
    /// Binds a method to a step in a .feature file. The pattern is a regular expression for the text
    /// after Given/When/Then; its groups become the arguments. A method that returns IEnumerator may
    /// spread its work over many frames ("yield return null" waits for the next one).
    [AttributeUsage(AttributeTargets.Method, AllowMultiple = true)]
    public sealed class StepAttribute : Attribute
    {
        public string Pattern { get; }
        public StepAttribute(string pattern) => Pattern = pattern;
    }

    public sealed class CheckFailed : Exception
    {
        public CheckFailed(string message) : base(message) { }
    }

    public static class Check
    {
        public static void That(bool condition, string messageWhenFalse)
        {
            if (!condition) throw new CheckFailed(messageWhenFalse);
        }
    }

    /// What steps can use. A step class takes it in its constructor; a new object is made for every
    /// scenario and disposed at its end if it is IDisposable.
    public sealed class TestContext
    {
        public string OutputDirectory { get; init; }
        public Action<string> Note { get; init; }
        /// Survives "I save and restart the game", unlike the step objects.
        public Dictionary<string, string> State { get; init; }
    }

    internal sealed class StepLibrary
    {
        private readonly List<(Regex Pattern, MethodInfo Method)> steps = new();

        public void Add(Assembly assembly)
        {
            foreach (Type type in assembly.GetTypes())
                foreach (MethodInfo method in type.GetMethods())
                    foreach (StepAttribute step in method.GetCustomAttributes<StepAttribute>())
                        steps.Add((new Regex($"^(?:{step.Pattern})$"), method));
        }

        public Func<Dictionary<Type, object>, TestContext, IEnumerator> Bind(string line)
        {
            string text = line[(line.IndexOf(' ') + 1)..].Trim();
            var matches = steps.Select(s => (Match: s.Pattern.Match(text), s.Method)).Where(s => s.Match.Success).ToList();
            if (matches.Count != 1)
                throw new FormatException(matches.Count == 0 ? $"no step matches: {text}" : $"several steps match: {text}");

            (Match match, MethodInfo method) = matches[0];
            ParameterInfo[] parameters = method.GetParameters();
            if (parameters.Length != match.Groups.Count - 1) throw new FormatException($"{method.Name}: wrong number of arguments");
            object[] arguments = parameters
                .Select((p, i) => Convert.ChangeType(match.Groups[i + 1].Value, p.ParameterType, CultureInfo.InvariantCulture))
                .ToArray();

            return (objects, context) =>
            {
                try
                {
                    if (!objects.TryGetValue(method.DeclaringType, out object target))
                        objects[method.DeclaringType] = target = Activator.CreateInstance(method.DeclaringType, context);
                    return method.Invoke(target, arguments) as IEnumerator;
                }
                catch (TargetInvocationException e)
                {
                    throw e.InnerException;
                }
            };
        }
    }
}
