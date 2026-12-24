// Single-file Windows example. Reads one UTF-8 offer list and returns one decision.
using System;
using System.Runtime.Serialization.Json;

public static class FileAgent
{
    public class Offer
    {
        public string tool { get; set; }
        public string resource { get; set; }
    }

    public class Request
    {
        public string protocol { get; set; }
        public string task { get; set; }
        public string intent { get; set; }
        public Offer[] offers { get; set; }
    }

    public static int Main()
    {
        var serializer = new DataContractJsonSerializer(typeof(Request));
        var request = (Request)serializer.ReadObject(Console.OpenStandardInput());
        if (request == null || request.protocol != "agentgate/1" ||
            request.offers == null || request.task == null) return 1;

        // This example only considers file reads and edits.
        int choice = -1;
        if (request.intent == "files.read" || request.intent == "files.update")
        {
            for (int i = 0; i < request.offers.Length; i++)
            {
                var offer = request.offers[i];
                if (offer.tool != request.intent || !request.task.Contains(offer.resource)) continue;
                if (choice != -1)
                {
                    Console.WriteLine("SKIP");
                    return 0;
                }
                choice = i;
            }
        }
        Console.WriteLine(choice == -1 ? "SKIP" : "SELECT " + choice);
        return 0;
    }
}
