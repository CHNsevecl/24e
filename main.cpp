#include "perspective.hpp"
#include "board_analyse.hpp"
#include "uart.hpp"
#include <charconv>
#include <poll.h>
#include <unistd.h>
#include <string_view>
#include <opencv4/opencv2/opencv.hpp>


using namespace cv;
using namespace std;


static VideoCapture openCamera() {
    std::string pipeline = 
        "libcamerasrc camera-name=/base/axi/pcie@1000120000/rp1/i2c@88000/imx708@1a ! "
        "video/x-raw, format=NV12, width=1920, height=1080 ! "
        "videoconvert ! "
        "video/x-raw, format=BGR ! "
        "appsink drop=true max-buffers=1";

    cv::VideoCapture cap(pipeline, cv::CAP_GSTREAMER);
    if (!cap.isOpened()) {
        std::cerr << "无法打开摄像头" << std::endl;
        return {};
    }
    for (int i = 0; i < 30; ++i) {
        Mat frame;
        cap >> frame; // 丢弃前30帧
    }
    return cap;
}

// 校正后的 A4 图约为 1 px/mm，直径 22 mm 的棋子即使相互接触，也有独立的距离峰值。
static vector<Point> centers(const Mat& hsv, bool black) {
    Mat mask, distance, maxima;
    if (black)
        inRange(hsv, Scalar(0, 0, 0), Scalar(179, 255, 110), mask);
    else
        inRange(hsv, Scalar(0, 0, 160), Scalar(179, 65, 255), mask);
    copyMakeBorder(mask, mask, 1, 1, 1, 1, BORDER_CONSTANT, Scalar(0));
    distanceTransform(mask, distance, DIST_L2, 5);
    dilate(distance, maxima, getStructuringElement(MORPH_RECT, Size(15, 15)));
    vector<Point> peaks, result;
    findNonZero((distance == maxima) & (distance >= 8) & (distance <= 14), peaks);
    sort(peaks.begin(), peaks.end(), [&](Point a, Point b) {
        return distance.at<float>(a) > distance.at<float>(b);
    });
    for (Point p : peaks) {
        p -= Point(1, 1);
        if (none_of(result.begin(), result.end(), [&](Point q) { return norm(p-q) < 16; }))
            result.push_back(p);
    }
    sort(result.begin(), result.end(), [](Point a, Point b) { return a.x < b.x; });
    return result;
}

static void saveScan(const Mat& warped, const PerspectiveResult& board) {
    vector<Point2f> corners(board.srcPts.begin(), board.srcPts.end());
    vector<Point2f> target{{0,0}, {3,0}, {3,3}, {0,3}};
    Mat toGrid = getPerspectiveTransform(corners, target);
    Mat hsv;
    cvtColor(warped, hsv, COLOR_BGR2HSV);
    FileStorage out("positions.json", FileStorage::WRITE);
    if (!out.isOpened() || !imwrite("warped.png", warped))
        CV_Error(Error::StsError, "无法保存识别结果");
    out << "coordinate_system" << "warped_px" << "width" << warped.cols
        << "height" << warped.rows << "corners" << "[";
    for (Point p : board.srcPts) out << "[" << p.x << p.y << "]";
    out << "]" << "pieces" << "[";
    for (bool black : {true, false}) {
        auto points = centers(hsv, black);
        if (points.empty()) continue;
        vector<Point2f> grid;
        perspectiveTransform(vector<Point2f>(points.begin(), points.end()), grid, toGrid);
        for (size_t i = 0; i < points.size(); ++i) {
            const Point2f pos = grid[i];
            // cell 为 0 表示盘外，1～9 从左上角开始按行编号。
            int cell = 0;
            if (pos.x >= 0 && pos.x < 3 && pos.y >= 0 && pos.y < 3)
                cell = 1 + int(pos.y) * 3 + int(pos.x);
            out << "{" << "color" << (black ? "black" : "white")
                << "x" << points[i].x << "y" << points[i].y << "cell" << cell << "}";
        }
    }
    out << "]";
}

static PerspectiveResult locateBoard(const Mat& paper, bool blue) {
    // 两种纸面都按当前亮度分离黑线，避免阴影并入网格；棋子仍在原彩色图上定位。
    Mat hsv, brightness, binary, input;
    cvtColor(paper, hsv, COLOR_BGR2HSV);
    extractChannel(hsv, brightness, 2);
    double cutoff = 0;
    auto detect = [&](double value, int flags = THRESH_BINARY) {
        cutoff = threshold(brightness, binary, value, 255, flags);
        cvtColor(binary, input, COLOR_GRAY2BGR);
        return a4_perspective_transform(input, "black", chessboard_width, chessboard_height);
    };
    auto board = detect(0, THRESH_BINARY | THRESH_OTSU);
    // 纸面较亮时，细线经过缩放后可能高于 Otsu 阈值。
    if (!blue && board.warped.empty() && cutoff < 180) {
        board = detect(min(180.0, cutoff + 20));
        if (board.warped.empty() && cutoff < 180) board = detect(180);
    }
    if (blue && !board.srcPts.empty()) {
        // 菱形棋盘按上、右、下、左排序，格号沿用校正后的行优先顺序。
        auto& pts = board.srcPts;
        auto top = min_element(pts.begin(), pts.end(), [](Point a, Point b) { return a.y < b.y; });
        rotate(pts.begin(), top, pts.end());
    }
    return board;
}

// 一次请求只处理一帧，客户端读完结果文件后才请求下一帧。
static int watchCamera(bool preview) {
    auto cap = openCamera();
    if (!cap.isOpened()) return 1;
    string request;
    Mat frame, display;
    while (true) {
        if (preview) {
            if (!cap.read(frame)) return 1;
            resize(frame, display, Size(800, 450), 0, 0, INTER_LINEAR);
            imshow("Origin", display);
            int key = waitKey(1);
            if (key == 27 || getWindowProperty("Origin", WND_PROP_VISIBLE) < 1) {
                destroyAllWindows();
                preview = false;
            }
            // 预览每帧刷新，只有 Python 发出请求时才运行棋盘检测。
            pollfd input{STDIN_FILENO, POLLIN, 0};
            if (poll(&input, 1, 0) == 0) continue;
        }
        if (!getline(cin, request)) break;
        if (request == "origin") {
            preview = true;
            continue;
        }
        if (!cap.read(frame)) return 1;
        const bool blue = request == "blue";
        auto paper = a4_perspective_transform(frame, blue ? "blue" : "green");
        if (!paper.warped.empty()) {
            auto board = locateBoard(paper.warped, blue);
            if (!board.warped.empty()) {
                saveScan(paper.warped, board);
                cout << "SCAN_OK" << endl;
                continue;
            }
        }
        cout << "SCAN_FAILED" << endl;
    }
    return 0;
}

static int sendMove(int argc, char** argv) {
    if (argc != 9) {
        cerr << "用法: ps --uart 设备 波特率 棋子序号 取X 取Y 放X 放Y\n";
        return 2;
    }
    auto number = [](string_view text) {
        int value;
        auto end = text.data() + text.size();
        auto parsed = from_chars(text.data(), end, value);
        if (parsed.ec != errc{} || parsed.ptr != end)
            throw invalid_argument("串口参数必须为整数");
        return value;
    };
    const int id = number(argv[4]);
    if (id < 1) throw invalid_argument("棋子序号应从 1 开始");
    string frames;
    for (int step = 0; step < 2; ++step) {
        frames += to_string(id) + " " + to_string(step)
            + " X:" + to_string(number(argv[5 + step * 2]))
            + " Y:" + to_string(number(argv[6 + step * 2])) + "\r\n";
    }
    UART port(argv[2], number(argv[3]));
    if (!port.open()) return 1;
    if (!port.send(frames)) {
        cerr << "写入串口失败，请检查下位机是否已收到部分数据\n";
        return 1;
    }
    return 0;
}

int main(int argc, char** argv) try {
    if (argc >= 2 && string(argv[1]) == "--watch")
        return watchCamera(argc == 3 && string(argv[2]) == "--origin");
    if (argc > 1 && string(argv[1]) == "--uart") return sendMove(argc, argv);
    const bool scan = argc > 1 && string(argv[1]) == "--scan";
    const bool blue = scan && argc > 2 && string(argv[2]) == "--blue";
    const int imageArg = blue ? 3 : 2;
    if (!scan) setenv("DISPLAY", ":0", 0);
    Mat img;
    if (scan && argc > imageArg) img = imread(argv[imageArg]);
    else {
        auto camera = openCamera();
        if (camera.isOpened()) camera >> img;
    }
    if (img.empty()) {
        cout << "无法读取图像，请检查路径" << endl;
        return -1;
    }

    if (!scan) cv::imwrite("original.jpg", img);

    cv::Mat warped = a4_perspective_transform(img, blue ? "blue" : "green").warped;
    if (warped.empty()) {
        cout << "透视变换失败" << endl;
        return -1;
    }

    if (!scan) cv::imwrite("a4_warped.jpg", warped);
    PerspectiveResult board = locateBoard(warped, blue);
    cv::Mat inside = board.warped;

    if (inside.empty()) {
        cerr << "未检测到黑色矩形" << endl;
        return -1;
    }
    if (scan) {
        saveScan(warped, board);
        return 0;
    }
    anlnayse(inside);
    cv::imwrite("inside.png", inside);

    find_chess(warped,board.srcPts);

    cv::imshow("Warped A4", warped);
    cv::imshow("chesssboard", inside);
    cv::waitKey(0);
} catch (const std::exception& error) {
    cerr << error.what() << endl;
    return 1;
}
