using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
using System.Threading;
using System.Diagnostics;
using System.IO.Pipes;
using LibreHardwareMonitor.Hardware;

internal static class Program
{
    public static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        var rows = new List<string>();
        Computer computer = null;
        NamedPipeClientStream pipe = null;
        try
        {
            var done = new ManualResetEvent(false);
            int pipeArg = Array.IndexOf(args, "--pipe");
            if (pipeArg >= 0)
            {
                string name = args[pipeArg + 1];
                if (!System.Text.RegularExpressions.Regex.IsMatch(name, "^AX206Sensors-[a-f0-9]{32}$"))
                    throw new ArgumentException("Invalid sensor pipe.");
                int ownerArg = Array.IndexOf(args, "--owner");
                Process owner = Process.GetProcessById(int.Parse(args[ownerArg + 1]));
                pipe = new NamedPipeClientStream(".", name, PipeDirection.Out);
                pipe.Connect(10000);
                var lifetime = new Thread(() => { owner.WaitForExit(); done.Set(); });
                lifetime.IsBackground = true;
                lifetime.Start();
            }
            computer = new Computer();
            computer.IsCpuEnabled = true;
            computer.IsGpuEnabled = true;
            computer.IsMotherboardEnabled = true;
            computer.IsControllerEnabled = true;
            computer.IsMemoryEnabled = true;
            computer.IsStorageEnabled = true;
            computer.IsPsuEnabled = true;
            computer.Open();
            bool stream = pipe != null || Array.IndexOf(args, "--stream") >= 0;
            if (stream && pipe == null)
            {
                var input = new Thread(() => { Console.ReadLine(); done.Set(); });
                input.IsBackground = true;
                input.Start();
            }
            do
            {
                rows.Clear();
                foreach (IHardware hardware in computer.Hardware)
                {
                    try { Walk(hardware, rows); }
                    catch (Exception ex) { Console.Error.WriteLine(ex.Message); }
                }
                string payload = "{\"sensors\":[" + string.Join(",", rows) + "]}";
                if (pipe == null)
                    Console.WriteLine(payload);
                else
                {
                    byte[] bytes = Encoding.UTF8.GetBytes(payload);
                    pipe.Write(bytes, 0, bytes.Length);
                    pipe.Flush();
                }
                if (!stream) break;
            } while (!done.WaitOne(1000));
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine(ex.Message);
        }
        finally
        {
            if (computer != null)
                computer.Close();
            if (pipe != null)
                pipe.Dispose();
        }

        return 0;
    }

    private static void Walk(IHardware hardware, List<string> rows)
    {
        hardware.Update();
        foreach (ISensor sensor in hardware.Sensors)
        {
            float? reading = sensor.Value;
            if (reading.HasValue && (float.IsNaN(reading.Value) || float.IsInfinity(reading.Value)))
                reading = null;
            rows.Add(string.Format(
                CultureInfo.InvariantCulture,
                "{{\"Name\":\"{0}\",\"SensorType\":\"{1}\",\"Value\":{2},\"Hardware\":\"{3}\",\"Identifier\":\"{4}\",\"HardwareType\":\"{5}\",\"Parent\":\"{6}\"}}",
                Esc(sensor.Name),
                Esc(sensor.SensorType.ToString()),
                reading.HasValue ? reading.Value.ToString(CultureInfo.InvariantCulture) : "null",
                Esc(hardware.Name),
                Esc(sensor.Identifier.ToString()),
                Esc(hardware.HardwareType.ToString()),
                Esc(hardware.Identifier.ToString())));
        }

        foreach (IHardware sub in hardware.SubHardware)
            Walk(sub, rows);
    }

    private static string Esc(string text)
    {
        if (string.IsNullOrEmpty(text))
            return "";
        return text.Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("\r", "\\r").Replace("\n", "\\n").Replace("\t", "\\t");
    }
}
