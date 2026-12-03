using System.Runtime.InteropServices;
using System.Security.Cryptography;
using Microsoft.Win32.SafeHandles;

namespace Hexalith.McpCli.Core.Settings;

/// <summary>Opens token input without an uncancellable native read on Linux pipes and stream sockets.</summary>
internal static class StdinTokenInput
{
    private const int StandardInput = 0;
    private const int Interrupted = 4;
    private const int WouldBlock = 11;

    internal static Stream Open()
    {
        if (OperatingSystem.IsLinux())
        {
            const int getPipeSize = 1032; // F_GETPIPE_SZ works on inherited anonymous and named pipes.
            if (GetDescriptorSetting(StandardInput, getPipeSize) >= 0)
            {
                const int nonblocking = 0x800;
                const int closeOnExec = 0x80000;
                int[] descriptors = new int[2];
                if (Pipe(descriptors, nonblocking | closeOnExec) != 0)
                {
                    throw new IOException("Unable to prepare redirected standard input.");
                }

                return new NonblockingInput(new SafeFileHandle(descriptors[0], ownsHandle: true),
                    new SafeFileHandle(descriptors[1], ownsHandle: true));
            }

            const int socketLevel = 1; // SOL_SOCKET
            const int socketType = 3; // SO_TYPE
            uint optionLength = sizeof(int);
            if (GetSocketOption(StandardInput, socketLevel, socketType, out int type, ref optionLength) == 0)
            {
                const int stream = 1; // SOCK_STREAM
                return type == stream ? new NonblockingInput() : throw new IOException("Unsupported redirected standard input.");
            }
        }

        return Console.OpenStandardInput();
    }

    [DllImport("libc", EntryPoint = "fcntl", SetLastError = true)]
    private static extern int GetDescriptorSetting(int descriptor, int command);

    [DllImport("libc", EntryPoint = "pipe2", SetLastError = true)]
    private static extern int Pipe([Out] int[] descriptors, int flags);

    [DllImport("libc", EntryPoint = "splice", SetLastError = true)]
    private static extern nint Splice(int input, nint inputOffset, SafeFileHandle output, nint outputOffset, nuint count, uint flags);

    [DllImport("libc", EntryPoint = "getsockopt", SetLastError = true)]
    private static extern int GetSocketOption(int descriptor, int level, int name, out int value, ref uint length);

    [DllImport("libc", EntryPoint = "recv", SetLastError = true)]
    private static extern nint Receive(int descriptor, [Out] byte[] buffer, nuint count, int flags);

    [DllImport("libc", EntryPoint = "read", SetLastError = true)]
    private static extern nint ReadNative(SafeFileHandle descriptor, [Out] byte[] buffer, nuint count);

    private sealed class NonblockingInput(SafeFileHandle? pipeRead = null, SafeFileHandle? pipeWrite = null) : Stream
    {
        private readonly byte[] _buffer = new byte[1024];

        public override bool CanRead => true;

        public override bool CanSeek => false;

        public override bool CanWrite => false;

        public override long Length => throw new NotSupportedException();

        public override long Position
        {
            get => throw new NotSupportedException();
            set => throw new NotSupportedException();
        }

        public override async ValueTask<int> ReadAsync(Memory<byte> buffer, CancellationToken cancellationToken = default)
        {
            cancellationToken.ThrowIfCancellationRequested();
            nuint capacity = (nuint)Math.Min(buffer.Length, _buffer.Length);
            if (capacity == 0)
            {
                return 0;
            }

            while (true)
            {
                cancellationToken.ThrowIfCancellationRequested();
                nint count;
                if (pipeRead is null)
                {
                    const int dontWait = 0x40; // MSG_DONTWAIT applies only to this receive.
                    count = Receive(StandardInput, _buffer, capacity, dontWait);
                }
                else
                {
                    count = ReadNative(pipeRead, _buffer, capacity);
                    if (count < 0 && Marshal.GetLastPInvokeError() == WouldBlock)
                    {
                        // Both ends are pipes. Move ready bytes without changing fd 0's shared
                        // flags or reopening its path, then read the bytes from our private pipe.
                        const uint nonblocking = 2; // SPLICE_F_NONBLOCK
                        count = Splice(StandardInput, 0, pipeWrite!, 0, capacity, nonblocking);
                        if (count > 0)
                        {
                            continue;
                        }
                    }
                }

                if (count >= 0)
                {
                    _buffer.AsMemory(0, (int)count).CopyTo(buffer);
                    CryptographicOperations.ZeroMemory(_buffer.AsSpan(0, (int)count));
                    return (int)count;
                }

                switch (Marshal.GetLastPInvokeError())
                {
                    case Interrupted:
                        continue;
                    case WouldBlock:
                        await Task.Delay(TimeSpan.FromMilliseconds(20), cancellationToken).ConfigureAwait(false);
                        break;
                    default:
                        throw new IOException("Unable to read redirected standard input.");
                }
            }
        }

        public override void Flush() => throw new NotSupportedException();

        public override int Read(byte[] buffer, int offset, int count) => throw new NotSupportedException();

        public override long Seek(long offset, SeekOrigin origin) => throw new NotSupportedException();

        public override void SetLength(long value) => throw new NotSupportedException();

        public override void Write(byte[] buffer, int offset, int count) => throw new NotSupportedException();

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                pipeRead?.Dispose();
                pipeWrite?.Dispose();
            }

            base.Dispose(disposing);
        }
    }
}
