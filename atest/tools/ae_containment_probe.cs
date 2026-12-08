// Controlled, host-local traffic probe for ApolloExplorer firewall rules.
//
// Build without elevation from atest/:
//   Add-Type -TypeDefinition (Get-Content -Raw tools\ae_containment_probe.cs) `
//     -OutputAssembly tools\ae_containment_probe.exe -OutputType ConsoleApplication
//
// Install the isomorphic rule shape explicitly under a distinct tag:
//   .\tools\install_ae_winuae_containment.ps1 -Action Install `
//     -ProgramPath .\tools\ae_containment_probe.exe -Tag rrc-probe `
//     -AmiGentPorts <registered-port>
//
// The Python verifier invokes only self-connections to 127.0.0.1 and one
// address assigned to this host. It never probes a physical or external host.

using System;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading.Tasks;

internal static class AeContainmentProbe
{
    private static int TcpSelf(IPAddress address, int port, int timeoutMs)
    {
        TcpListener listener = new TcpListener(address, port);
        listener.Start(1);
        try
        {
            Task<TcpClient> accepted = listener.AcceptTcpClientAsync();
            using (TcpClient client = new TcpClient(address.AddressFamily))
            {
                Task connected = client.ConnectAsync(address, port);
                if (!connected.Wait(timeoutMs))
                {
                    return 2;
                }
                if (!accepted.Wait(timeoutMs))
                {
                    return 3;
                }
                using (TcpClient peer = accepted.Result)
                {
                    return peer.Connected && client.Connected ? 0 : 4;
                }
            }
        }
        catch (AggregateException)
        {
            return 5;
        }
        catch (SocketException)
        {
            return 6;
        }
        finally
        {
            listener.Stop();
        }
    }

    private static int UdpSelf(IPAddress address, int port, int timeoutMs)
    {
        byte[] marker = Encoding.ASCII.GetBytes("ATEST_AE_CONTAINMENT");
        try
        {
            using (UdpClient receiver = new UdpClient(
                new IPEndPoint(address, port)))
            using (UdpClient sender = new UdpClient(address.AddressFamily))
            {
                receiver.Client.ReceiveTimeout = timeoutMs;
                sender.Send(marker, marker.Length, new IPEndPoint(address, port));
                IPEndPoint remote = new IPEndPoint(address, 0);
                byte[] received = receiver.Receive(ref remote);
                return Encoding.ASCII.GetString(received) == "ATEST_AE_CONTAINMENT"
                    ? 0
                    : 7;
            }
        }
        catch (SocketException)
        {
            return 8;
        }
    }

    public static int Main(string[] args)
    {
        if (args.Length != 4)
        {
            Console.Error.WriteLine(
                "usage: ae_containment_probe <tcp-self|udp-self> " +
                "<local-address> <port> <timeout-ms>");
            return 64;
        }
        IPAddress address;
        int port;
        int timeoutMs;
        if (!IPAddress.TryParse(args[1], out address)
            || !Int32.TryParse(args[2], out port)
            || !Int32.TryParse(args[3], out timeoutMs)
            || port < 1
            || port > 65535
            || timeoutMs < 1)
        {
            Console.Error.WriteLine("invalid address, port or timeout");
            return 65;
        }
        if (args[0] == "tcp-self")
        {
            return TcpSelf(address, port, timeoutMs);
        }
        if (args[0] == "udp-self")
        {
            return UdpSelf(address, port, timeoutMs);
        }
        Console.Error.WriteLine("unknown mode");
        return 66;
    }
}
