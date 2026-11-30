using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

namespace Zone2BridgeV2
{
    /// <summary>
    /// ②번 구역 클린 v2 무설치 브리지 (Factory I/O Modbus TCP Client ↔ GX Simulator2)
    /// • [STAThread] + Reflection Type.InvokeMember 직접 COM 호출 (dynamic DLR 제거!)
    /// • x64 / x86 단일 소스 겸용, ②번 전용 대역만 접근 (X/Y 1100~112F, M2501~2699, D2030~2032, D2500~2564)
    /// • 배터리 셀 등급 규격: ① R=0 → 재측정(5) / ② V<350 or V>380 or R>60 → NG(9)
    ///                        ③ V×R: A < 11000 <= B < 16500 <= C (코드 1 / 2 / 3)
    /// </summary>
    internal class MxComPlc
    {
        private Type _type;
        private object _obj;
        private string _progId;
        private bool _useK4Write = true;
        private bool _useK4Read = true;

        public string ProgId { get { return _progId; } }

        private static string FormatExceptionSafe(Exception ex)
        {
            if (ex == null) return "Unknown error";
            StringBuilder sb = new StringBuilder();
            Exception cur = ex;
            int depth = 0;
            while (cur != null && depth < 4)
            {
                if (depth > 0) sb.Append(" >> ");
                int hr = Marshal.GetHRForException(cur);
                sb.Append(cur.GetType().Name);
                sb.Append("(0x");
                sb.Append(hr.ToString("X8"));
                sb.Append("): ");
                try { sb.Append(cur.Message); } catch { sb.Append("(message unavailable)"); }
                cur = cur.InnerException;
                depth++;
            }
            return sb.ToString();
        }

        public bool Connect(int stationNo)
        {
            string[] progIds = Environment.Is64BitProcess
                ? new string[]
                {
                    "ActUtlType64.ActUtlWrap",
                    "ActUtlType64.ActUtlType64",
                    "ActUtlType64Lib.ActUtlType64",
                    "ActUtlType.ActUtlType64",
                    "ActUtlType.ActUtlType"
                }
                : new string[]
                {
                    "ActUtlType.ActUtlType",
                    "ActUtlTypeLib.ActUtlType"
                };

            foreach (string pid in progIds)
            {
                Type t = null;
                object inst = null;
                try
                {
                    t = Type.GetTypeFromProgID(pid);
                    if (t == null) continue;
                    inst = Activator.CreateInstance(t);
                    if (inst == null) continue;

                    Console.WriteLine("[MX Component COM 생성] " + pid + " (" + (Environment.Is64BitProcess ? "x64" : "x86") + ")");

                    t.InvokeMember(
                        "ActLogicalStationNumber",
                        BindingFlags.SetProperty,
                        null,
                        inst,
                        new object[] { stationNo });

                    object openObj = t.InvokeMember(
                        "Open",
                        BindingFlags.InvokeMethod,
                        null,
                        inst,
                        null);

                    int openRet = Convert.ToInt32(openObj);
                    if (openRet != 0)
                    {
                        Console.WriteLine(string.Format("[PLC 연결 실패] {0} Open() 반환 코드: 0x{1:X8}", pid, openRet));
                        Console.WriteLine("  확인1: GX Works2 > Debug > Start/Stop Simulation 이 RUN 상태인지 확인");
                        Console.WriteLine("  확인2: Communication Settings Utility 국번 " + stationNo + " (Zone2_sim) 확인");
                        try { Marshal.ReleaseComObject(inst); } catch { }
                        return false;
                    }

                    _type = t;
                    _obj = inst;
                    _progId = pid;
                    return true;
                }
                catch (Exception ex)
                {
                    Console.WriteLine("[시도 실패] " + pid + " : " + FormatExceptionSafe(ex));
                    if (inst != null)
                    {
                        try { Marshal.ReleaseComObject(inst); } catch { }
                    }
                }
            }

            Console.WriteLine("[오류] 사용 가능한 MX Component COM 객체를 열지 못했습니다.");
            return false;
        }

        public int SetDevice(string dev, int val)
        {
            try
            {
                object ret = _type.InvokeMember(
                    "SetDevice",
                    BindingFlags.InvokeMethod,
                    null,
                    _obj,
                    new object[] { dev, val });
                return Convert.ToInt32(ret);
            }
            catch
            {
                try
                {
                    object ret2 = _type.InvokeMember(
                        "SetDevice2",
                        BindingFlags.InvokeMethod,
                        null,
                        _obj,
                        new object[] { dev, (short)val });
                    return Convert.ToInt32(ret2);
                }
                catch
                {
                    return -1;
                }
            }
        }

        public bool TryGetDevice(string dev, out int val)
        {
            val = 0;
            try
            {
                ParameterModifier pm = new ParameterModifier(2);
                pm[0] = false;
                pm[1] = true;
                ParameterModifier[] mods = new ParameterModifier[] { pm };
                object[] args = new object[] { dev, 0 };
                object ret = _type.InvokeMember(
                    "GetDevice",
                    BindingFlags.InvokeMethod,
                    null,
                    _obj,
                    args,
                    mods,
                    null,
                    null);
                if (Convert.ToInt32(ret) == 0)
                {
                    val = Convert.ToInt32(args[1]);
                    return true;
                }
            }
            catch { }

            try
            {
                ParameterModifier pm2 = new ParameterModifier(2);
                pm2[0] = false;
                pm2[1] = true;
                ParameterModifier[] mods2 = new ParameterModifier[] { pm2 };
                object[] args2 = new object[] { dev, (short)0 };
                object ret2 = _type.InvokeMember(
                    "GetDevice2",
                    BindingFlags.InvokeMethod,
                    null,
                    _obj,
                    args2,
                    mods2,
                    null,
                    null);
                if (Convert.ToInt32(ret2) == 0)
                {
                    val = Convert.ToInt32(args2[1]);
                    return true;
                }
            }
            catch { }

            return false;
        }

        public int GetDeviceSafe(string dev)
        {
            int v;
            return TryGetDevice(dev, out v) ? v : 0;
        }

        public void WriteXWord(int baseHex, int prevVal, int newVal)
        {
            if (_useK4Write)
            {
                if (SetDevice("K4X" + baseHex.ToString("X"), newVal & 0xFFFF) == 0) return;
                _useK4Write = false;
            }
            for (int b = 0; b < 16; b++)
            {
                int mask = 1 << b;
                bool changed = (prevVal > 0xFFFF) || ((prevVal & mask) != (newVal & mask));
                if (changed)
                {
                    int bitVal = ((newVal & mask) != 0) ? 1 : 0;
                    SetDevice("X" + (baseHex + b).ToString("X"), bitVal);
                }
            }
        }

        public int ReadYWord(int baseHex)
        {
            if (_useK4Read)
            {
                int v;
                if (TryGetDevice("K4Y" + baseHex.ToString("X"), out v)) return v & 0xFFFF;
                _useK4Read = false;
            }
            int acc = 0;
            for (int b = 0; b < 16; b++)
            {
                if (GetDeviceSafe("Y" + (baseHex + b).ToString("X")) != 0)
                {
                    acc |= (1 << b);
                }
            }
            return acc;
        }

        public void Close()
        {
            if (_obj != null && _type != null)
            {
                try { _type.InvokeMember("Close", BindingFlags.InvokeMethod, null, _obj, null); } catch { }
                try { Marshal.ReleaseComObject(_obj); } catch { }
                _obj = null;
            }
        }
    }

    internal class Program
    {
        private const int PLC_STATION_NO = 1;
        private const string MODBUS_HOST = "127.0.0.1";
        private const int MODBUS_PORT = 502;
        private const int POLL_MS = 30;
        private const string DB_LOG_CSV = "zone2_v2_db_log.csv";
        private const string REWORK_LOG_CSV = "zone2_v2_rework_id_log.csv";

        private static readonly object _memLock = new object();
        private static readonly byte[] _coils = new byte[128];
        private static readonly byte[] _discreteInputs = new byte[128];
        private static readonly short[] _holdingRegs = new short[64];
        private static readonly short[] _inputRegs = new short[64];
        private static int _clientCount = 0;
        private static volatile bool _stopRequested = false;

        private static int _injectMode = 0;
        private static readonly Random _rng = new Random();
        private static int _simCellId = 1000;
        private static int _cycleGradeIdx = 0;
        private static readonly int[] _cycleGrades = new int[] { 1, 2, 3, 5, 9 };

        private static int _lastVoltInt = 0;
        private static int _lastResInt = 0;

        // 재측정 구간(R1 앞 입구 비전 D2031 → MC5 뒤 출구 비전 D2032) FIFO 원래 ID 승계
        private static readonly Queue<int> _reworkOrigQueue = new Queue<int>();
        private static readonly Queue<int> _reworkInPhysQueue = new Queue<int>();
        private static readonly Dictionary<int, int> _physToOrigId = new Dictionary<int, int>();
        private static readonly Dictionary<int, int> _reworkCountMap = new Dictionary<int, int>();
        private static bool _upperAllIdMode = false;
        private static int _prevRunState = 0;
        private static int _cachedInh = 0;

        // A / B / C / NG 출구별 원래 ID 추적 큐 (PLC D2584~D2587 기록용)
        private static readonly Queue<int[]> _idQueueA = new Queue<int[]>();
        private static readonly Queue<int[]> _idQueueB = new Queue<int[]>();
        private static readonly Queue<int[]> _idQueueC = new Queue<int[]>();
        private static int _ngWaitId = 0;
        private static int _ngWaitGrade = 0;

        [STAThread]
        private static void Main(string[] args)
        {
            try { Console.OutputEncoding = Encoding.UTF8; } catch { }
            Console.WriteLine("============================================================================");
            Console.WriteLine("  ②번 구역 클린 v2 브리지 (Pivot 4대 · 1.7초 · 전용 대역 · 등급 1/2/3/5/9)");
            Console.WriteLine("============================================================================");

            MxComPlc plc = new MxComPlc();
            if (!plc.Connect(PLC_STATION_NO))
            {
                Console.WriteLine("\n아무 키나 누르면 종료합니다...");
                try { Console.ReadKey(true); } catch { }
                return;
            }
            Console.WriteLine("[PLC 연결 성공] Logical Station = " + PLC_STATION_NO + " (" + plc.ProgId + ")");

            TcpListener server = null;
            try
            {
                server = new TcpListener(IPAddress.Parse(MODBUS_HOST), MODBUS_PORT);
                server.Start();
                Thread acceptThread = new Thread(() => AcceptLoop(server));
                acceptThread.IsBackground = true;
                acceptThread.Start();
                Console.WriteLine("[Modbus TCP 서버 대기 중] " + MODBUS_HOST + ":" + MODBUS_PORT + " (Factory I/O 에서 CONNECT 클릭!)");
            }
            catch (Exception ex)
            {
                Console.WriteLine("[포트 502 열기 실패] " + ex.Message);
                plc.Close();
                try { Console.ReadKey(true); } catch { }
                return;
            }

            EnsureCsvHeader();
            Console.WriteLine("");
            Console.WriteLine("  [조작키 (100% ②번 전용 대역 M2501~2699 / D2561 만 사용)]");
            Console.WriteLine("   1 : M2699 (② 단독 운전) ON / OFF 토글");
            Console.WriteLine("   2 : M2508 (분기 억제 · Pivot A/B/C 미작동 순환 테스트) ON / OFF 토글");
            Console.WriteLine("   3 : M2510 (MC5 ON=Lid / OFF=Base, Y110A) 전환");
            Console.WriteLine("   4 : M2507 (Emitter 4 초기 빈 컨베이어 수동 1발 발사!)");
            Console.WriteLine("   5 : 상단 Vision 자동 등급주입 모드 전환 (공식분포 → 1/2/3/5/9 순환 → 수동)");
            Console.WriteLine("   6 : 수동 1건 즉시 등급 주입 (D2561 + M2544 펄스)");
            Console.WriteLine("   7 : M2509 (카운터 C300~C302 리셋 1회)");
            Console.WriteLine("   Q : 안전 종료");
            Console.WriteLine("============================================================================");

            int[] prevX = new int[] { 0x10000, 0x10000 };
            int[] prevD = new int[] { 0x10000, 0x10000, 0x10000, 0x10000, 0x10000 };
            int[] yWords = new int[4];
            int prevVision11 = 0;
            int prevVision2 = 0;
            int prevVision12 = 0;
            int cycle = 0;

            try
            {
                while (!_stopRequested)
                {
                    if (Console.KeyAvailable)
                    {
                        ConsoleKey key = Console.ReadKey(true).Key;
                        if (key == ConsoleKey.Q)
                        {
                            _stopRequested = true;
                            break;
                        }
                        HandleKey(plc, key);
                    }

                    int x0, x1;
                    short[] dCur = new short[5];
                    lock (_memLock)
                    {
                        x0 = Pack16Bits(_coils, 0);
                        x1 = Pack16Bits(_coils, 16);
                        for (int i = 0; i < 5; i++) dCur[i] = _holdingRegs[i];
                    }

                    int prevX0Bits = (prevX[0] > 0xFFFF) ? 0 : prevX[0];
                    if (x0 != prevX[0]) { plc.WriteXWord(0x1100, prevX[0], x0); prevX[0] = x0; }
                    if (x1 != prevX[1]) { plc.WriteXWord(0x1110, prevX[1], x1); prevX[1] = x1; }

                    // DS_A(bit0) / DS_B(bit1) / DS_C(bit2) / DS_1(bit3) 상승 엣지 시 출구별 원래 ID 추적
                    if (_prevRunState == 1)
                    {
                        int rise = x0 & (~prevX0Bits);
                        if ((rise & 0x01) != 0 && _idQueueA.Count > 0)
                        {
                            int[] item = _idQueueA.Dequeue();
                            if (item[1] == 1 && _cachedInh == 0)
                            {
                                plc.SetDevice("D2584", item[0]);
                                Console.WriteLine("\n[A 분류 완료] Cell ID=" + item[0] + " → Pivot A (D2584=" + item[0] + ")");
                            }
                            else
                            {
                                _idQueueB.Enqueue(item);
                            }
                        }
                        if ((rise & 0x02) != 0 && _idQueueB.Count > 0)
                        {
                            int[] item = _idQueueB.Dequeue();
                            if (item[1] == 2 && _cachedInh == 0)
                            {
                                plc.SetDevice("D2585", item[0]);
                                Console.WriteLine("\n[B 분류 완료] Cell ID=" + item[0] + " → Pivot B (D2585=" + item[0] + ")");
                            }
                            else
                            {
                                _idQueueC.Enqueue(item);
                            }
                        }
                        if ((rise & 0x04) != 0 && _idQueueC.Count > 0)
                        {
                            int[] item = _idQueueC.Dequeue();
                            if (item[1] == 3 && _cachedInh == 0)
                            {
                                plc.SetDevice("D2586", item[0]);
                                Console.WriteLine("\n[C 분류 완료] Cell ID=" + item[0] + " → Pivot C (D2586=" + item[0] + ")");
                            }
                            else
                            {
                                _ngWaitId = item[0];
                                _ngWaitGrade = item[1];
                            }
                        }
                        if ((rise & 0x08) != 0)
                        {
                            if (_ngWaitGrade == 9 && _ngWaitId > 0)
                            {
                                plc.SetDevice("D2587", _ngWaitId);
                                Console.WriteLine("\n[NG 분기 완료] Cell ID=" + _ngWaitId + " → Pivot 0 (D2587=" + _ngWaitId + ")");
                            }
                            _ngWaitId = 0;
                            _ngWaitGrade = 0;
                        }
                    }

                    for (int i = 0; i < 5; i++)
                    {
                        if (dCur[i] != prevD[i])
                        {
                            plc.SetDevice("D" + (2030 + i), (int)dCur[i]);
                            prevD[i] = dCur[i];
                        }
                    }

                    int curV11 = dCur[0];
                    int curV2 = dCur[1];
                    int curV12 = dCur[2];
                    if (curV11 > 9 || _physToOrigId.ContainsKey(curV11)) _upperAllIdMode = true;
                    bool v11Triggered = _upperAllIdMode
                        ? (curV11 > 0 && curV11 != prevVision11)
                        : (curV11 > 0 && prevVision11 == 0);
                    if (v11Triggered && _injectMode != 2)
                    {
                        int forced = 0;
                        if (_injectMode == 1)
                        {
                            forced = _cycleGrades[_cycleGradeIdx % _cycleGrades.Length];
                            _cycleGradeIdx++;
                        }
                        int overrideId = 0;
                        if (_physToOrigId.ContainsKey(curV11))
                        {
                            overrideId = _physToOrigId[curV11];
                            int backCnt = _reworkCountMap.ContainsKey(overrideId) ? _reworkCountMap[overrideId] : 1;
                            Console.WriteLine(
                                "\n[상단 재합류 ID 추적] 물리ID=" + curV11 +
                                " → 원래ID=" + overrideId + " (재측정 " + backCnt + "회차 복귀)");
                        }
                        else if (_upperAllIdMode)
                        {
                            overrideId = curV11;
                        }
                        InjectGradeToPlc(plc, forced, curV11, curV12, "AUTO_VS11", overrideId);
                    }
                    if (curV2 > 0 && curV2 != prevVision2)
                    {
                        int origId = _physToOrigId.ContainsKey(curV2) ? _physToOrigId[curV2] : curV2;
                        _reworkOrigQueue.Enqueue(origId);
                        _reworkInPhysQueue.Enqueue(curV2);
                        int curCnt = _reworkCountMap.ContainsKey(origId) ? _reworkCountMap[origId] : 0;
                        plc.SetDevice("D2579", origId);
                        plc.SetDevice("D2583", _reworkOrigQueue.Count);
                        SaveReworkCsv("IN_READ", origId, curV2, 0, curCnt, _reworkOrigQueue.Count);
                        Console.WriteLine(
                            "\n[재측정 입구 ID 읽기] 입구물리ID=" + curV2 +
                            " → 원래ID=" + origId +
                            " 큐 적재 (D2579=" + origId + " | 대기큐=" + _reworkOrigQueue.Count + ")");
                    }
                    if (curV12 > 0 && curV12 != prevVision12)
                    {
                        int origId = curV12;
                        int inPhysId = 0;
                        string evTag = "OUT_NO_QUEUE";
                        if (_reworkOrigQueue.Count > 0)
                        {
                            origId = _reworkOrigQueue.Dequeue();
                            inPhysId = _reworkInPhysQueue.Dequeue();
                            evTag = "OUT_ASSIGNED";
                        }
                        int rwCnt = _reworkCountMap.ContainsKey(origId) ? (_reworkCountMap[origId] + 1) : 1;
                        _reworkCountMap[origId] = rwCnt;
                        _physToOrigId[curV12] = origId;

                        plc.SetDevice("D2580", origId);
                        plc.SetDevice("D2581", curV12);
                        plc.SetDevice("D2582", rwCnt);
                        plc.SetDevice("D2583", _reworkOrigQueue.Count);
                        SaveReworkCsv(evTag, origId, inPhysId, curV12, rwCnt, _reworkOrigQueue.Count);
                        Console.WriteLine(
                            "\n[MC5 출구 ID 승계 완료] 새물리ID=" + curV12 +
                            " ← 원래ID=" + origId +
                            " 부여! (재측정 " + rwCnt + "회차 | D2580=" + origId + " D2581=" + curV12 + " | 대기큐=" + _reworkOrigQueue.Count + ")");
                    }
                    prevVision11 = curV11;
                    prevVision2 = curV2;
                    prevVision12 = curV12;

                    yWords[0] = plc.ReadYWord(0x1100);
                    yWords[1] = plc.ReadYWord(0x1110);
                    yWords[2] = plc.ReadYWord(0x1120);
                    yWords[3] = plc.ReadYWord(0x1130);

                    int beltOn = 0;
                    lock (_memLock)
                    {
                        Unpack16Bits(yWords[0], _discreteInputs, 0);
                        Unpack16Bits(yWords[1], _discreteInputs, 16);
                        Unpack16Bits(yWords[2], _discreteInputs, 32);
                        Unpack16Bits(yWords[3], _discreteInputs, 48);
                        for (int ci = 16; ci < 64; ci++)
                        {
                            if (_discreteInputs[ci] != 0) beltOn++;
                        }
                    }

                    cycle++;
                    if (cycle % 10 == 0)
                    {
                        int m2501 = plc.GetDeviceSafe("M2501");
                        if (_prevRunState == 1 && m2501 == 0)
                        {
                            ResetReworkTracking(plc);
                        }
                        _prevRunState = m2501;

                        int m2508 = plc.GetDeviceSafe("M2508");
                        _cachedInh = m2508;
                        int m2510 = plc.GetDeviceSafe("M2510");
                        int qA = plc.GetDeviceSafe("D2500");
                        int curGrade = plc.GetDeviceSafe("D2564");
                        int connCnt = Thread.VolatileRead(ref _clientCount);
                        string st = (connCnt > 0) ? ("CONN(" + connCnt + ")") : "WAIT";

                        Console.Write(
                            "\r[FIO:" + st + "] RUN=" + m2501 +
                            " INH=" + m2508 +
                            " LID=" + m2510 +
                            " Belt=" + beltOn + "/48" +
                            " | " + ModeToText(_injectMode) +
                            " | 셀:" + FormatVolt(_lastVoltInt) + " " + _lastResInt + "mΩ [" + GradeToText(curGrade) + "]" +
                            " | QA=" + qA + " RWQ=" + _reworkOrigQueue.Count + "   ");
                    }

                    Thread.Sleep(POLL_MS);
                }
            }
            catch (Exception ex)
            {
                Console.WriteLine("\n[예외 발생] " + ex.GetType().Name + ": " + ex.Message);
            }
            finally
            {
                _stopRequested = true;
                try { plc.SetDevice("M2699", 0); } catch { }
                try { if (server != null) server.Stop(); } catch { }
                try { plc.Close(); } catch { }
                Console.WriteLine("\n[안전 종료] M2699=OFF 및 연결 해제 완료.");
            }
        }

        private static int JudgeGradeCode(int voltInt, int resInt)
        {
            if (resInt == 0) return 5;
            if (voltInt < 350 || voltInt > 380 || resInt > 60) return 9;
            int prod = voltInt * resInt;
            if (prod < 11000) return 1;
            if (prod < 16500) return 2;
            return 3;
        }

        private static string FormatVolt(int voltInt)
        {
            return (voltInt / 100.0).ToString("0.00") + "V";
        }

        private static string GradeToText(int code)
        {
            if (code == 1) return "A";
            if (code == 2) return "B";
            if (code == 3) return "C";
            if (code == 5) return "재측정";
            if (code == 9) return "NG";
            return "대기";
        }

        private static string ModeToText(int mode)
        {
            if (mode == 0) return "자동:공식분포";
            if (mode == 1) return "자동:순환12359";
            return "수동모드";
        }

        private static void InjectGradeToPlc(MxComPlc plc, int forcedGrade, int vs11, int vs12, string srcTag, int overrideCellId)
        {
            int usedCellId;
            if (overrideCellId > 0)
            {
                usedCellId = overrideCellId;
            }
            else
            {
                _simCellId++;
                usedCellId = _simCellId;
            }
            int voltInt;
            int resInt;

            if (forcedGrade == 0)
            {
                if (_rng.Next(100) < 4)
                {
                    voltInt = _rng.Next(350, 381);
                    resInt = 0;
                }
                else
                {
                    voltInt = _rng.Next(349, 382);
                    resInt = _rng.Next(15, 62);
                }
            }
            else if (forcedGrade == 1) { voltInt = 360; resInt = 25; }
            else if (forcedGrade == 2) { voltInt = 365; resInt = 38; }
            else if (forcedGrade == 3) { voltInt = 375; resInt = 52; }
            else if (forcedGrade == 5) { voltInt = 365; resInt = 0; }
            else { voltInt = 349; resInt = 61; }

            int grade = JudgeGradeCode(voltInt, resInt);
            _lastVoltInt = voltInt;
            _lastResInt = resInt;

            plc.SetDevice("D2561", grade);
            plc.SetDevice("M2544", 1);
            Thread.Sleep(80);
            plc.SetDevice("M2544", 0);

            if (plc.GetDeviceSafe("M2501") == 1 && grade > 0 && _idQueueA.Count < 18)
            {
                _prevRunState = 1;
                _idQueueA.Enqueue(new int[] { usedCellId, grade });
            }

            SaveDbCsv(usedCellId, voltInt, resInt, grade, vs11, vs12, srcTag);
        }

        private static void HandleKey(MxComPlc plc, ConsoleKey key)
        {
            if (key == ConsoleKey.D1 || key == ConsoleKey.NumPad1)
            {
                int nxt = (plc.GetDeviceSafe("M2699") == 0) ? 1 : 0;
                plc.SetDevice("M2699", nxt);
                Console.WriteLine("\n[조작] M2699 (② 단독 운전) = " + nxt);
            }
            else if (key == ConsoleKey.D2 || key == ConsoleKey.NumPad2)
            {
                int nxt = (plc.GetDeviceSafe("M2508") == 0) ? 1 : 0;
                plc.SetDevice("M2508", nxt);
                _cachedInh = nxt;
                Console.WriteLine("\n[조작] M2508 (분기 억제 스위치) = " + nxt);
            }
            else if (key == ConsoleKey.D3 || key == ConsoleKey.NumPad3)
            {
                int nxt = (plc.GetDeviceSafe("M2510") == 0) ? 1 : 0;
                plc.SetDevice("M2510", nxt);
                Console.WriteLine("\n[조작] M2510 (Y110A) = " + nxt + (nxt == 1 ? " (Lid 모드)" : " (Base 모드)"));
            }
            else if (key == ConsoleKey.D4 || key == ConsoleKey.NumPad4)
            {
                plc.SetDevice("M2507", 1);
                Thread.Sleep(150);
                plc.SetDevice("M2507", 0);
                Console.WriteLine("\n[조작] M2507 (Emitter 4 초기 1발 수동 발사!)");
            }
            else if (key == ConsoleKey.D5 || key == ConsoleKey.NumPad5)
            {
                _injectMode = (_injectMode + 1) % 3;
                Console.WriteLine("\n[조작] 등급 주입 모드 변경 → " + ModeToText(_injectMode));
            }
            else if (key == ConsoleKey.D6 || key == ConsoleKey.NumPad6)
            {
                int forced = 0;
                if (_injectMode == 1 || _injectMode == 2)
                {
                    forced = _cycleGrades[_cycleGradeIdx % _cycleGrades.Length];
                    _cycleGradeIdx++;
                }
                int v11 = 0, v12 = 0;
                lock (_memLock) { v11 = _holdingRegs[0]; v12 = _holdingRegs[2]; }
                InjectGradeToPlc(plc, forced, v11, v12, "MANUAL_KEY6", 0);
            }
            else if (key == ConsoleKey.D7 || key == ConsoleKey.NumPad7)
            {
                plc.SetDevice("M2509", 1);
                Thread.Sleep(150);
                plc.SetDevice("M2509", 0);
                Console.WriteLine("\n[조작] M2509 (카운터 C300~C302 리셋 완료)");
            }
        }

        private static int Pack16Bits(byte[] arr, int start)
        {
            int w = 0;
            for (int b = 0; b < 16; b++)
            {
                if (arr[start + b] != 0) w |= (1 << b);
            }
            return w;
        }

        private static void Unpack16Bits(int word, byte[] arr, int start)
        {
            for (int b = 0; b < 16; b++)
            {
                arr[start + b] = ((word & (1 << b)) != 0) ? (byte)1 : (byte)0;
            }
        }

        private static void ResetReworkTracking(MxComPlc plc)
        {
            _reworkOrigQueue.Clear();
            _reworkInPhysQueue.Clear();
            _physToOrigId.Clear();
            _reworkCountMap.Clear();
            _idQueueA.Clear();
            _idQueueB.Clear();
            _idQueueC.Clear();
            _ngWaitId = 0;
            _ngWaitGrade = 0;
            _upperAllIdMode = false;
            plc.SetDevice("D2579", 0);
            plc.SetDevice("D2580", 0);
            plc.SetDevice("D2581", 0);
            plc.SetDevice("D2582", 0);
            plc.SetDevice("D2583", 0);
            plc.SetDevice("D2584", 0);
            plc.SetDevice("D2585", 0);
            plc.SetDevice("D2586", 0);
            plc.SetDevice("D2587", 0);
        }

        private static void EnsureCsvHeader()
        {
            if (!File.Exists(DB_LOG_CSV))
            {
                File.WriteAllText(
                    DB_LOG_CSV,
                    "Timestamp,Source,CellID,VoltInt,ResInt,GradeCode,Vision11,Vision12_ID,ScadaVolt,ScadaGrade\r\n",
                    new UTF8Encoding(true));
            }
            if (!File.Exists(REWORK_LOG_CSV))
            {
                File.WriteAllText(
                    REWORK_LOG_CSV,
                    "Timestamp,Event,OrigID,InPhysID,OutPhysID,ReworkCount,QueueLen\r\n",
                    new UTF8Encoding(true));
            }
        }

        private static void SaveReworkCsv(string evTag, int origId, int inPhysId, int outPhysId, int rwCnt, int qLen)
        {
            string ts = DateTime.Now.ToString("yyyy/MM/dd HH:mm:ss");
            string row = ts + "," + evTag + "," + origId + "," + inPhysId + "," + outPhysId + "," + rwCnt + "," + qLen + "\r\n";
            File.AppendAllText(REWORK_LOG_CSV, row, new UTF8Encoding(true));
        }

        private static void SaveDbCsv(int cellId, int voltInt, int resInt, int gradeCode, int vs11, int vs12, string srcTag)
        {
            string ts = DateTime.Now.ToString("yyyy/MM/dd HH:mm:ss");
            string scadaV = FormatVolt(voltInt);
            string scadaG = GradeToText(gradeCode);
            string row = ts + "," + srcTag + "," + cellId + "," + voltInt + "," + resInt + "," + gradeCode + "," + vs11 + "," + vs12 + "," + scadaV + "," + scadaG + "\r\n";
            File.AppendAllText(DB_LOG_CSV, row, new UTF8Encoding(true));
            Console.WriteLine(
                "\n[등급 주입 · DB 기록] " + srcTag +
                " | ID=" + cellId +
                " | 전압=" + scadaV + "(" + voltInt + ")" +
                " | 저항=" + resInt + "mΩ" +
                " | V×R=" + (voltInt * resInt) +
                " → D2561=" + gradeCode + " [" + scadaG + "]");
        }

        private static void AcceptLoop(TcpListener server)
        {
            while (!_stopRequested)
            {
                try
                {
                    TcpClient client = server.AcceptTcpClient();
                    Thread th = new Thread(() => ClientSession(client));
                    th.IsBackground = true;
                    th.Start();
                }
                catch
                {
                    if (_stopRequested) break;
                }
            }
        }

        private static void ClientSession(TcpClient client)
        {
            client.NoDelay = true;
            Interlocked.Increment(ref _clientCount);
            Console.WriteLine("\n[클라이언트 접속 성공] " + client.Client.RemoteEndPoint);
            try
            {
                using (NetworkStream stream = client.GetStream())
                {
                    while (!_stopRequested && client.Connected)
                    {
                        byte[] mbap6 = ReadExact(stream, 6);
                        if (mbap6 == null) break;
                        int txHi = mbap6[0];
                        int txLo = mbap6[1];
                        int len = (mbap6[4] << 8) | mbap6[5];
                        if (len < 2) continue;
                        byte[] body = ReadExact(stream, len);
                        if (body == null) break;

                        byte unitId = body[0];
                        byte fc = body[1];
                        byte[] respBody = HandlePdu(unitId, fc, body);

                        byte[] resp = new byte[6 + respBody.Length];
                        resp[0] = (byte)txHi;
                        resp[1] = (byte)txLo;
                        resp[2] = 0x00;
                        resp[3] = 0x00;
                        resp[4] = (byte)(respBody.Length >> 8);
                        resp[5] = (byte)(respBody.Length & 0xFF);
                        Array.Copy(respBody, 0, resp, 6, respBody.Length);
                        stream.Write(resp, 0, resp.Length);
                    }
                }
            }
            catch { }
            finally
            {
                Interlocked.Decrement(ref _clientCount);
                try { client.Close(); } catch { }
                Console.WriteLine("\n[클라이언트 연결 종료] 남은 접속: " + Thread.VolatileRead(ref _clientCount));
            }
        }

        private static byte[] ReadExact(NetworkStream stream, int size)
        {
            byte[] buf = new byte[size];
            for (int i = 0; i < size; i++)
            {
                int b = stream.ReadByte();
                if (b < 0) return null;
                buf[i] = (byte)b;
            }
            return buf;
        }

        private static byte[] HandlePdu(byte unitId, byte fc, byte[] body)
        {
            lock (_memLock)
            {
                if (fc == 0x01 || fc == 0x02)
                {
                    int start = (body[2] << 8) | body[3];
                    int qty = (body[4] << 8) | body[5];
                    int byteCnt = (qty + 7) / 8;
                    byte[] resp = new byte[3 + byteCnt];
                    resp[0] = unitId;
                    resp[1] = fc;
                    resp[2] = (byte)byteCnt;
                    byte[] src = (fc == 0x01) ? _coils : _discreteInputs;
                    for (int i = 0; i < qty; i++)
                    {
                        int idx = start + i;
                        if (idx < src.Length && src[idx] != 0)
                        {
                            resp[3 + (i / 8)] |= (byte)(1 << (i % 8));
                        }
                    }
                    return resp;
                }

                if (fc == 0x03 || fc == 0x04)
                {
                    int start = (body[2] << 8) | body[3];
                    int qty = (body[4] << 8) | body[5];
                    byte[] resp = new byte[3 + qty * 2];
                    resp[0] = unitId;
                    resp[1] = fc;
                    resp[2] = (byte)(qty * 2);
                    short[] src = (fc == 0x03) ? _holdingRegs : _inputRegs;
                    for (int i = 0; i < qty; i++)
                    {
                        int val = ((start + i) < src.Length) ? (src[start + i] & 0xFFFF) : 0;
                        resp[3 + i * 2] = (byte)(val >> 8);
                        resp[4 + i * 2] = (byte)(val & 0xFF);
                    }
                    return resp;
                }

                if (fc == 0x05)
                {
                    int addr = (body[2] << 8) | body[3];
                    int val = (body[4] << 8) | body[5];
                    if (addr < _coils.Length) _coils[addr] = (val == 0xFF00) ? (byte)1 : (byte)0;
                    return new byte[] { unitId, fc, body[2], body[3], body[4], body[5] };
                }

                if (fc == 0x06)
                {
                    int addr = (body[2] << 8) | body[3];
                    short val = (short)((body[4] << 8) | body[5]);
                    if (addr < _holdingRegs.Length) _holdingRegs[addr] = val;
                    return new byte[] { unitId, fc, body[2], body[3], body[4], body[5] };
                }

                if (fc == 0x0F)
                {
                    int start = (body[2] << 8) | body[3];
                    int qty = (body[4] << 8) | body[5];
                    int byteCnt = body[6];
                    for (int i = 0; i < qty; i++)
                    {
                        int bIdx = i / 8;
                        int bitPos = i % 8;
                        if (bIdx < byteCnt && (start + i) < _coils.Length)
                        {
                            _coils[start + i] = ((body[7 + bIdx] & (1 << bitPos)) != 0) ? (byte)1 : (byte)0;
                        }
                    }
                    return new byte[] { unitId, fc, body[2], body[3], body[4], body[5] };
                }

                if (fc == 0x10)
                {
                    int start = (body[2] << 8) | body[3];
                    int qty = (body[4] << 8) | body[5];
                    for (int i = 0; i < qty; i++)
                    {
                        int off = 7 + i * 2;
                        if ((off + 1) < body.Length && (start + i) < _holdingRegs.Length)
                        {
                            _holdingRegs[start + i] = (short)((body[off] << 8) | body[off + 1]);
                        }
                    }
                    return new byte[] { unitId, fc, body[2], body[3], body[4], body[5] };
                }

                return new byte[] { unitId, (byte)(fc | 0x80), 0x01 };
            }
        }
    }
}
