// Single clock domain. adc_tick is an event, never a request to retry.
// POLICY=1: pair accepted samples. POLICY=2: select original odd indices and restart FIR.
// Counter width W defaults to 16. Only policies 1 and 2 are supported.
module stream_decimator #(parameter POLICY=2, W=16) (
    input wire clk, rst, adc_tick,
    input wire signed [15:0] adc_data,
    output wire [W-1:0] adc_seq,
    output wire admit, drop, store, pop,
    output reg [2:0] level,
    output reg [W-1:0] lost,
    output wire overflow,
    output wire f_take, f_gap,
    output wire [W-1:0] f_seq,
    output wire signed [15:0] f_data,
    output wire m_valid, input wire m_ready,
    output wire signed [15:0] m_data,
    output reg [W-1:0] m_seq,
    output reg m_short
);
    reg [W-1:0] serial;
    reg gap_pending, pair_odd;
    reg [4:0] runlen; // preceding contiguous samples, capped at 26
    reg [W+16:0] mem [0:3];
    reg [1:0] rd, wr;
    wire nonempty = level != 0;
    wire ready_i;
    wire offered = nonempty || adc_tick;
    wire [W+16:0] arriving = {gap_pending,serial,adc_data};
    wire [W+16:0] head = nonempty ? mem[rd] : arriving;
    assign adc_seq = serial;
    assign f_take = offered && ready_i;
    assign f_seq = head[W+15:16];
    assign f_data = head[15:0];
    assign f_gap = f_take && head[W+16];
    assign pop = f_take && nonempty;
    assign admit = !rst && adc_tick && (level < 4 || pop);
    assign drop = !rst && adc_tick && !admit;
    assign store = admit && (nonempty || !ready_i);
    assign overflow = |lost;
    wire produce = (POLICY == 2) ? f_seq[0] : pair_odd;

    // Attach the marker to the next admitted sample. Older queued words retire first.
    wire restart = (POLICY == 2) && f_gap;
    halfband core (
        .clk(clk), .rst(rst), .cut(restart), .emit(produce),
        .s_valid(offered), .s_ready(ready_i), .s_data(f_data),
        .m_valid(m_valid), .m_ready(m_ready), .m_data(m_data)
    );

    always @(posedge clk) begin
        if (rst) begin
            serial <= 0;
            lost <= 0;
            gap_pending <= 0;
            rd <= 0;
            wr <= 0;
            level <= 0;
            pair_odd <= 0;
            runlen <= 0;
            m_seq <= 0;
            m_short <= 0;
        end else begin
            if (adc_tick) begin
                serial <= serial + 1'b1;
                gap_pending <= drop;
            end
            if (drop && !(&lost)) lost <= lost + 1'b1;
            if (store) begin
                mem[wr] <= arriving;
                wr <= wr + 1'b1;
            end
            if (pop) rd <= rd + 1'b1;
            case ({store,pop})
                2'b10: level <= level + 1'b1;
                2'b01: level <= level - 1'b1;
                default: level <= level;
            endcase
            if (f_take) begin
                pair_odd <= !pair_odd;
                if (f_gap) runlen <= 1;
                else if (runlen < 26) runlen <= runlen + 1'b1;
                if (produce) begin
                    m_seq <= f_seq;
                    m_short <= f_gap || (runlen < 26);
                end
            end
        end
    end
endmodule
