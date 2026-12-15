#include "perspective.hpp"
#include <algorithm>
#include <cmath>

using namespace cv;
using namespace std;

// 先按顺时针排序，再选取最靠左上的角作为默认起点。
vector<Point2f> orderPoints(vector<Point2f> pts) {
    Point2f center;
    for (const auto& point : pts) center += point;
    center *= 1.0f / pts.size();

    sort(pts.begin(), pts.end(), [center](Point2f a, Point2f b) {
        return atan2(a.y - center.y, a.x - center.x)
             < atan2(b.y - center.y, b.x - center.x);
    });
    auto first = min_element(pts.begin(), pts.end(), [](Point2f a, Point2f b) {
        return a.x + a.y < b.x + b.y;
    });
    rotate(pts.begin(), first, pts.end());
    return pts;
}

PerspectiveResult a4_perspective_transform(const Mat& img, std::string color, int papers_width, int papers_height) {
    Mat hsv, edged;
    cvtColor(img, hsv, COLOR_BGR2HSV);

    // HSV 颜色阈值
    Scalar lower;
    Scalar upper;
    
    {
        int color_index = color_dict.at(color);

        switch(color_index){
            case 0:
                lower = cv::Scalar(0, 0, 0);
                upper = cv::Scalar(179, 255, 180);
                break;
            case 1:
                lower = cv::Scalar(35, 60, 50);
                upper = cv::Scalar(85, 255, 255);
                break;
            case 2:
                lower = cv::Scalar(90, 70, 50);
                upper = cv::Scalar(135, 255, 255);
                break;
            default:
                std::cout << "颜色不支持" << std::endl;
                break;
        }
    }
    

    inRange(hsv, lower, upper, edged);

    // 闭运算，填补小孔洞
    Mat kernel = getStructuringElement(MORPH_RECT, Size(5, 5));
    morphologyEx(edged, edged, MORPH_CLOSE, kernel);

    // 2. 找轮廓
    vector<vector<Point>> contours;
    findContours(edged, contours, RETR_EXTERNAL, CHAIN_APPROX_SIMPLE);

    // 3. 筛选面积最大的四边形
    vector<Point2f> srcPts;
    vector<Point> srcPts_return;
    double maxArea = 0;

    for (auto& c : contours) {
        double area = contourArea(c);
        if (area < 1000) continue; // 过滤小轮廓

        // 多边形逼近
        vector<Point> approx;
        double peri = arcLength(c, true);
        approxPolyDP(c, approx, 0.02 * peri, true);

        if (approx.size() == 4 && isContourConvex(approx) && area > maxArea) {
            maxArea = area;
            srcPts.clear();
            for (auto& p : approx) srcPts.push_back(Point2f(p.x, p.y));
        }
    }

    if (srcPts.size() != 4) {
        cout << "未检测到四边形，请尝试手动选点或调整参数" << endl;
        return {Mat(), srcPts_return};
    }

    // 4. 排序角点
    srcPts = orderPoints(srcPts);
    if (color == "black" && papers_width == papers_height) {
        // 约 45° 时，顶部和左侧角点的 x+y 接近。按纸面方向将顶部定为 1 号格。
        const auto top = min_element(srcPts.begin(), srcPts.end(),
            [](Point2f a, Point2f b) { return a.y < b.y; });
        const double tolerance = 0.10 * norm(srcPts[1] - srcPts[0]);
        if (top->x + top->y <= srcPts[0].x + srcPts[0].y + tolerance) {
            rotate(srcPts.begin(), top, srcPts.end());
        }
    } else if (papers_width != papers_height) {
        const double firstPair = norm(srcPts[0] - srcPts[1]) + norm(srcPts[2] - srcPts[3]);
        const double secondPair = norm(srcPts[1] - srcPts[2]) + norm(srcPts[3] - srcPts[0]);
        if ((firstPair > secondPair) != (papers_width > papers_height)) {
            rotate(srcPts.begin(), srcPts.begin() + 1, srcPts.end());
        }
    }

    // 5. A4 纸真实坐标（单位：mm），按 左上→右上→右下→左下
    vector<Point2f> dstPts = {
        Point2f(0, 0),
        Point2f(papers_width, 0),
        Point2f(papers_width, papers_height),
        Point2f(0, papers_height)
    };

    // 6. 计算透视变换矩阵
    Mat M = getPerspectiveTransform(srcPts, dstPts);

    // 7. 执行透视变换，输出尺寸 210×297（1像素 = 1毫米）
    Mat warped;
    warpPerspective(img, warped, M, Size(papers_width, papers_height));

    srcPts_return.assign(srcPts.begin(), srcPts.end());
    return {warped,srcPts_return};
}
