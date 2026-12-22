
using System;
using System.Linq;
using cAlgo.API;

namespace cAlgo.Robots
{
    [Robot(TimeZone = TimeZones.UTC,
        AccessRights = AccessRights.None)]
    public class GoldQuantScalper : Robot
    {
        [Parameter("Volume (Lots)", DefaultValue = 0.01,
            MinValue = 0.01)]
        public double Lots { get; set; }

        [Parameter("Stop Loss (Pips)", DefaultValue = 30,
            MinValue = 1)]
        public double StopLossPips { get; set; }

        [Parameter("Take Profit (Pips)", DefaultValue = 15,
            MinValue = 1)]
        public double TakeProfitPips { get; set; }

        [Parameter("Entry Distance (Pips)",
            DefaultValue = 10, MinValue = 1)]
        public double EntryPips { get; set; }

        [Parameter("Max Spread (Pips)",
            DefaultValue = 8, MinValue = 0.1)]
        public double MaxSpreadPips { get; set; }

        [Parameter("Max Positions", DefaultValue = 3,
            MinValue = 1, MaxValue = 20)]
        public int MaxPositions { get; set; }

        [Parameter("Refresh Seconds", DefaultValue = 3,
            MinValue = 1)]
        public int RefreshSeconds { get; set; }

        [Parameter("Max Daily Loss (%)",
            DefaultValue = 5, MinValue = 0)]
        public double MaxDailyLoss { get; set; }

        [Parameter("Enable Buy", DefaultValue = true)]
        public bool EnableBuy { get; set; }

        [Parameter("Enable Sell", DefaultValue = true)]
        public bool EnableSell { get; set; }

        private const string BotLabel = "GoldQuantV1";
        private DateTime _lastRefresh;
        private DateTime _day;
        private double _dayStartEquity;
        private bool _dailyStopped;
        private double _volume;

        protected override void OnStart()
        {
            _volume = Symbol.NormalizeVolumeInUnits(
                Symbol.QuantityToVolumeInUnits(Lots),
                RoundingMode.Down);

            if (_volume < Symbol.VolumeInUnitsMin)
            {
                Print("ERROR: Volume below broker minimum.");
                Stop();
                return;
            }

            _day = Server.Time.Date;
            _dayStartEquity = Account.Equity;
            _lastRefresh = DateTime.MinValue;

            Print("Gold Quant Scalper V1.0 started");
            Print("Symbol: {0}", SymbolName);
            Print("Volume: {0}", _volume);
            Print("Pip Size: {0}", Symbol.PipSize);
        }

        protected override void OnTick()
        {
            if (Server.Time.Date != _day)
            {
                _day = Server.Time.Date;
                _dayStartEquity = Account.Equity;
                _dailyStopped = false;
            }

            if (MaxDailyLoss > 0 && _dayStartEquity > 0)
            {
                double lossPercent =
                    (_dayStartEquity - Account.Equity)
                    / _dayStartEquity * 100.0;

                if (lossPercent >= MaxDailyLoss)
                {
                    if (!_dailyStopped)
                    {
                        _dailyStopped = true;
                        CancelBotOrders();
                        Print("Daily loss limit reached.");
                    }

                    return;
                }
            }

            if (_dailyStopped)
                return;

            if ((Server.Time - _lastRefresh).TotalSeconds
                < RefreshSeconds)
                return;

            _lastRefresh = Server.Time;

            double spreadPips =
                Symbol.Spread / Symbol.PipSize;

            if (spreadPips > MaxSpreadPips)
            {
                CancelBotOrders();
                return;
            }

            int openCount = Positions.FindAll(
                BotLabel, SymbolName).Length;

            if (openCount >= MaxPositions)
            {
                CancelBotOrders();
                return;
            }

            // Refresh the pending order pair.
            CancelBotOrders();

            int available = MaxPositions - openCount;

            if (available <= 0)
                return;

            double distance = EntryPips * Symbol.PipSize;

            double buyPrice = Math.Round(
                Symbol.Ask + distance, Symbol.Digits);

            double sellPrice = Math.Round(
                Symbol.Bid - distance, Symbol.Digits);

            if (EnableBuy && available > 0)
            {
                var buy = PlaceStopOrder(
                    TradeType.Buy,
                    SymbolName,
                    _volume,
                    buyPrice,
                    BotLabel,
                    StopLossPips,
                    TakeProfitPips);

                if (!buy.IsSuccessful)
                    Print("Buy Stop error: {0}", buy.Error);

                available--;
            }

            if (EnableSell && available > 0)
            {
                var sell = PlaceStopOrder(
                    TradeType.Sell,
                    SymbolName,
                    _volume,
                    sellPrice,
                    BotLabel,
                    StopLossPips,
                    TakeProfitPips);

                if (!sell.IsSuccessful)
                    Print("Sell Stop error: {0}", sell.Error);
            }
        }

        private void CancelBotOrders()
        {
            var orders = PendingOrders
                .Where(o => o.Label == BotLabel &&
                            o.SymbolName == SymbolName)
                .ToArray();

            foreach (var order in orders)
            {
                var result = CancelPendingOrder(order);

                if (!result.IsSuccessful)
                    Print("Cancel error: {0}", result.Error);
            }
        }

        protected override void OnStop()
        {
            CancelBotOrders();
            Print("Gold Quant Scalper V1.0 stopped.");
        }
    }
}
